---
layout: default
title: "Volatility Target Sizer"
grand_parent: English
parent: Skill Guides
nav_order: 76
lang_peer: /ja/skills/volatility-target-sizer/
permalink: /en/skills/volatility-target-sizer/
generated: false
---

# Volatility Target Sizer
{: .no_toc }

Calculate a holding weight and trade quantity for a single asset or a fixed-weight portfolio from your price CSV. For research, compare a rule that uses benchmark volatility to raise exposure and strategy volatility to reduce it. You choose the targets, lookbacks, cap and band.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/volatility-target-sizer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/volatility-target-sizer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

Volatility Target Sizer turns a price history into a holding weight that aims at an annualized volatility you choose, and turns the gap between that weight and your current holding into a share quantity. Everything it does is arithmetic on your CSV: the realized volatility of the last N returns, a raw weight equal to `target_vol / realized_vol`, a cap, a band that suppresses small changes, an optional trend multiplier, and the quantity to trade.

> **Sizing arithmetic only.** This skill does not recommend buying or selling, and it makes no claim about returns, drawdowns or any other result of using it. Status is `experimental`. Every number in this guide is an illustrative input or an output computed from synthetic data; none is a recommended value and none has been validated. Costs, slippage, taxes and borrowing interest are not modelled.
{: .warning }

**What it solves:**
- Converts "I want about this much volatility" into a weight and a share count, with every step shown in the report
- Keeps small recalculations from producing trades, through a no-trade band
- Sizes a single asset, a 2x ETF, a crypto series with a 365-day year, or a fixed-weight multi-asset mix
- Records where every parameter came from, so no number is mistaken for a tool default

**Key capabilities:**
- `single` sizes one asset and `portfolio` scales your fixed weights by the portfolio's own realized volatility. Both require `--target-vol`, `--cap`, `--band`, `--lookback`, `--periods-per-year` and `--band-mode`.
- `asymmetric` compares two volatility estimates for research only. Example 10 lists its separate inputs and decision rule.
- Optional trend multiplier (`--trend-sma`, `--trend-multiplier`, `--trend-delay-sessions`) and post-band multiplier
- Quantities rounded toward zero, whole shares by default, `--fractional --share-precision N` as in Position Sizer
- Signal at the close, execution at the next open; `--as-of` never reads later rows
- Fail-closed input checks: on any error nothing is written and the exit code is 1

---

## 2. Prerequisites

- **API Key:** None. The skill does not use the network.
- **Python 3.9+:** Standard library only. No extra packages.
- **Single asset.** Supply a CSV with a header row, one date column (ISO `YYYY-MM-DD`, ascending, no duplicates) and one price column. Use split- and dividend-adjusted closes. Declare the adjustment with `--price-adjustment`. The tool cannot verify it and warns if the value is `unknown`.
- **Wide CSV for portfolio mode:** a date column plus one column per asset, named by the symbols you pass in `--weights`.
- **Asymmetric research.** Supply benchmark closes and strategy net asset values (NAV) in separate CSVs with matching dates.
- **Parameters you decide.** Choose target volatility, cap, band, lookback and periods per year. For `single` and `portfolio`, also select a band mode. See `references/parameter_guidance.md` in the skill.

> The bundled `assets/sample_prices_synthetic.csv` is generated data. It is not the price history of any real instrument, and it is used only for the examples and the tests.
{: .tip }

---

## 3. Quick Start

Tell Claude:

```
I hold 80% of my account in one fund and have a price CSV. Using a 20-return window, 252 periods per year, a target volatility of 0.20, a cap of 1.5 and a band of 0.10, what weight and quantity does the arithmetic give? (These parameter values are only examples.)
```

Claude asks for any parameter you did not give. It does not fill one in for you. To run the script directly on the bundled synthetic sample (illustrative values; not recommended, not validated):

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv skills/volatility-target-sizer/assets/sample_prices_synthetic.csv \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --price-adjustment declared-adjusted \
  --current-weight 0.8 --account-equity 100000 \
  --output-dir reports/
```

On the synthetic sample (signal date 2025-03-21) the report shows a realized annualized volatility of about 0.1666, a raw target of about 1.2005, a final target weight of about 1.2005, and a BUY of 367 units at a reference price of 109.079. These figures describe the synthetic file and the example inputs only. Because the cap is above 1.0, the report also carries a borrowing warning.

---

## 4. How It Works

The steps below describe single-asset sizing. Example 7 covers portfolio scaling and example 10 covers the asymmetric research rule.

1. **Read and validate the CSV.** Dates must be ISO, ascending and unique. Prices must be finite and greater than zero. Any problem stops the run before a file is written.
2. **Cut at `--as-of`.** Rows after that date are dropped without being read into the calculation. Without it the last row is the signal date.
3. **Measure volatility.** Simple returns, the sample standard deviation (ddof=1) of the last `lookback` returns, times `sqrt(periods_per_year)`.
4. **Compute the raw target and apply the cap.** `raw = target_vol / realized_vol`, then `capped = min(raw, cap)`. The cap comes first.
5. **Apply the band.** In `posted-target` mode the posted target changes only when the capped value moves by more than `band + 1e-9` from it. The first usable value initializes it.
6. **Apply the optional multipliers after the band.** `final = posted x (M if the close is at or below its SMA) x M2`.
7. **Decide whether a rebalance is indicated and compute the quantity.** `(final - current_weight) x account_equity / reference_price`, rounded toward zero.
8. **Write the JSON and Markdown reports** with the disclaimer, your parameters marked as user supplied, the stage table, the warnings and the input provenance.

| Stage | What happens |
|-------|--------------|
| raw | `target_vol / realized_vol` |
| capped | `min(raw, cap)` |
| posted | previous posted value unless the band is exceeded |
| trend | multiplier `M` only when the close is at or below its SMA |
| final | `posted x trend x post-band multiplier` |

**Band modes**

| Mode | Rebalance is indicated when | Needs |
|------|----------------------------|-------|
| `posted-target` | the posted target updated, or the trend state changed the final target | nothing more; `--posted-target` if you keep a record |
| `holdings` | the final target differs from `--current-weight` by more than the band | `--current-weight` |

---

## 5. Usage Examples

All parameter values below are illustrative. They are not recommendations and have not been validated.

### Example 1: Single asset on the synthetic sample

**Prompt:**
```
Run the volatility arithmetic on the sample file with a target of 0.20, cap 1.5, band 0.10 and a 20-return window.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv skills/volatility-target-sizer/assets/sample_prices_synthetic.csv \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --price-adjustment declared-adjusted \
  --current-weight 0.8 --account-equity 100000 \
  --output-dir reports/
```

The report lists the volatility, each stage of the target, the rebalance decision and the warnings. The posted target in this run was rebuilt by replaying the CSV, so the report warns that it depends on the CSV start date.

### Example 2: Supply your own posted target

**Prompt:**
```
Last time the posted target was 1.30. Use that instead of replaying the file.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --posted-target 1.30 --current-weight 0.8 --account-equity 100000 \
  --output-dir reports/
```

`band_state.origin` becomes `user_supplied`, and the CSV start date no longer matters. Copy `target.posted_after` from the new report for the next run.

### Example 3: Compare with actual holdings

**Prompt:**
```
Ignore the posted-target history and tell me whether my holding is more than one band away from the target.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.0 --band 0.10 --band-mode holdings \
  --current-weight 0.5 --account-equity 50000 \
  --output-dir reports/
```

The posted target is not used. A rebalance is indicated when `|final - current_weight|` exceeds the band.

### Example 4: Trend multiplier and post-band multiplier

**Prompt:**
```
Apply a multiplier of 0.5 when the close is at or below its 200-row average, and a further 0.9 afterwards.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --trend-sma 200 --trend-multiplier 0.5 --post-band-multiplier 0.9 \
  --output-dir reports/
```

Both multipliers are applied after the band, so they do not enter the posted-target state. With fewer than 201 rows (SMA window + delay sessions + 1) the run fails; the trend test is never silently skipped.

### Example 5: A 2x ETF

**Prompt:**
```
My fund resets daily at 2x. Size it from its own prices with a cap of 1.0.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv etf_prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.0 --band 0.10 --band-mode posted-target \
  --leverage-factor 2 --output-dir reports/
```

Volatility is measured on the ETF's own prices and the cap is yours. `--leverage-factor` changes nothing in the calculation; it only adds `implied_underlying_exposure = final x 2` for reference. A daily-reset product does not follow a fixed multiple of its underlying over several days, so that figure is not an exposure guarantee. There is no mode that derives an ETF weight from an index's volatility.

### Example 6: A crypto series with a 365-day year

**Prompt:**
```
BTC daily closes, 365 periods per year, 30-return window.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv btc_prices.csv --lookback 30 --periods-per-year 365 \
  --asset-class crypto --target-vol 0.40 --cap 1.0 --band 0.10 \
  --band-mode holdings --current-weight 0.5 --account-equity 50000 \
  --output-dir reports/
```

With `--asset-class crypto` every calendar day must be present; a missing day is an error. The daily close convention and the venue are your responsibility, and the report marks the series as user supplied.

### Example 7: A fixed-weight portfolio

**Prompt:**
```
Hold SPY and TLT at 60/40. Scale the pair to a target volatility of 0.10.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py portfolio \
  --prices-csv wide_prices.csv --weights SPY=0.6,TLT=0.4 \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.10 --cap 1.0 --band 0.05 --band-mode posted-target \
  --holdings SPY=0.55,TLT=0.30 --account-equity 100000 \
  --output-dir reports/
```

Your weights are applied as fixed to the window's returns. The scale `k = min(target_vol / portfolio_vol, cap)` multiplies every weight, and the remainder is cash. A negative cash weight means borrowing. Rows without a price for every selected asset are dropped, and the count is reported.

### Example 8: Look at an earlier date

**Prompt:**
```
What would the arithmetic have said as of 2025-01-31?
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv skills/volatility-target-sizer/assets/sample_prices_synthetic.csv \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --as-of 2025-01-31 --output-dir reports/
```

Later rows are not read; adding rows after the as-of date leaves the output unchanged.

### Example 9: Fractional shares

**Prompt:**
```
My broker supports fractional shares. Show quantities to 3 decimals.
```

**Command:**
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.0 --band 0.10 --band-mode holdings \
  --current-weight 0.1 --account-equity 1000 --fractional --share-precision 3 \
  --output-dir reports/
```

### Example 10 — Asymmetric exposure for research

Use adjusted benchmark closes (`date,close`) and strategy NAV (`date,nav`). Use `--nav-basis unitized` for NAV per unit with external deposits and withdrawals already neutralized. Use `--nav-basis no-external-flows` only if the history has no external cash flows.

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py asymmetric \
  --benchmark-csv benchmark.csv --strategy-csv strategy.csv --nav-basis unitized \
  --as-of 2026-03-02 --next-open 2026-03-03T09:30:00-05:00 --prior-weight 0.75 \
  --benchmark-lookback 20 --strategy-lookback 60 --periods-per-year 252 \
  --benchmark-target-vol 0.12 --strategy-target-vol 0.10 \
  --cap 1 --band 0.05 --output-dir reports/
```

Every option shown except `--output-dir` is required. Both files must have identical, ascending, unique dates through and including `--as-of`. This example needs at least 61 aligned rows for 60 returns. Gaps exceeding five calendar days in either window stop the run unless you change the limit with `--max-gap-days`. The calculation uses data through the close. Supply the next session's opening time with its UTC offset as the effective time.

Each series uses its own lookback and target with the `single` posted-target calculation. Both start from `--prior-weight` and apply the cap before the band, without multipliers. Only moves strictly greater than `band + 1e-9` qualify.

1. Use the strategy weight if it qualifies for a decrease, even when the benchmark also qualifies for an increase.
2. Otherwise use the benchmark weight if it qualifies for an increase.
3. Otherwise keep the prior weight.

For example, with the prior weight of 75% and a five-point band above, a benchmark candidate of 90% and a strategy candidate of 60% give a final weight of 60%. The JSON and Markdown reports show the branch, reason and both single-series comparisons. This research mode produces no orders.

---

## 6. Understanding the Output

For `single` and `portfolio`, the skill writes `volatility_target_sizer_<single|portfolio>_<signal date>.json` and `.md` to `--output-dir`. A second run for the same date adds a time suffix to avoid overwriting. The Markdown report opens with the disclaimer and a statement that every parameter value was supplied by you. See example 10 for the `asymmetric` report.

### Key JSON Fields

| Field | Description |
|-------|-------------|
| `schema_version` | `"1.0"` |
| `parameters.source` | Always `user_supplied`. The tool has no defaults for these values |
| `execution` | `signal_at_close_execute_next_open`: the signal is fixed at the close of `signal_date` and executed at the next session open |
| `volatility.realized_annualized` | Sample standard deviation of the window's returns times `sqrt(periods_per_year)` |
| `target.raw_uncapped`, `target.capped` | Raw target and the value after the cap |
| `target.cap_binding` | True when the raw target was above the cap. A statement of fact about the arithmetic |
| `target.posted_before`, `target.posted_after` | Band state before and after this signal date. Carry `posted_after` into the next run with `--posted-target` |
| `target.band_state.origin` | `replayed_from_csv` (depends on the CSV start date), `user_supplied`, or `not_used` (`holdings` mode) |
| `target.final_target_weight`, `target.cash_weight` | Weight after the multipliers and `1 - final`. Negative cash means borrowing |
| `rebalance.needed`, `rebalance.rule` | Whether a rebalance is indicated and why (`band_triggered`, `trend_state_changed`, `holdings_gap`, `none`) |
| `rebalance.side`, `rebalance.trade_quantity` | BUY, SELL or NONE and the quantity, rounded toward zero |
| `implied_underlying_exposure` | Present only with `--leverage-factor`: `final x L`, for reference |
| `input_provenance` | File name, SHA-256, row counts, first and last date, price column, the adjustment you declared and the rows dropped after `--as-of` |
| `warnings` | Every applicable warning, always ending with the arithmetic-only statement |

Portfolio reports replace `volatility` and `target` with `portfolio_vol` and `scale_k`, and add `weights`, `target_weights`, `cash_weight` and `per_asset[]`.

### Warnings you may see

- Cap above 1.0: the target needs borrowing; borrowing cost, margin maintenance and forced-liquidation risk are not in the calculation.
- The posted target was replayed from the CSV, so it depends on the CSV start date.
- Price adjustment is `unknown` or declared unadjusted.
- Date gaps (equities: more than 5 calendar days; market holidays are not checked).
- The cap is binding.
- A rebalance is indicated but no quantity was computed because `--current-weight` or `--account-equity` was not given.
- A daily-reset leveraged product does not track a fixed multiple of its underlying.

---

## 7. Tips & Best Practices

- **Decide the parameters yourself.** The skill has no recommended target volatility, cap, band or window. Examples in this guide exist so that commands run, not because any value is suggested.
- **Keep your own posted target.** Copy `target.posted_after` into `--posted-target` on the next run so the result does not depend on where the CSV starts.
- **Use adjusted prices and declare it.** `--price-adjustment declared-adjusted` removes the `unknown` warning only if it is true.
- **Treat a cap above 1.0 as a borrowing decision.** The tool does not model borrowing cost, margin or forced liquidation. Check them with your broker before using such a cap.
- **Remember the timing.** The signal comes from the close of the signal date and the trade is assumed at the next open. A gap overnight is not seen.
- **Read the warnings.** They are part of the output on purpose.
- **Do not over-read the sample.** The synthetic file shows the mechanics. It says nothing about any real market.
- **Use a different tool to test an approach historically.** This skill does no backtesting; see Backtest Expert.

---

## 8. Combining with Other Skills

| Workflow | How to Combine |
|----------|---------------|
| **Stop-based sizing** | [Position Sizer]({{ '/en/skills/position-sizer/' | relative_url }}) sizes one trade from a stop distance. This skill sizes a holding from volatility and has no stop. Use whichever matches your question |
| **Daily volatility table** | `stanley-druckenmiller-investment` holds a table of daily portfolio-variation targets of 0.10% to 0.40% (`skills/stanley-druckenmiller-investment/scripts/allocation_engine.py`, `daily_vol_target`). That is a different unit and purpose and is not used here |
| **Historical testing** | [Backtest Expert]({{ '/en/skills/backtest-expert/' | relative_url }}) is the place to test an approach. This skill has no backtest engine |
| **Loss and exit rules** | Drawdown Circuit Breaker and [Exit Manager]({{ '/en/skills/exit-manager/' | relative_url }}) are independent of this skill. No workflow connects them |

---

## 9. Troubleshooting

### "Error: INSUFFICIENT_DATA: ..."

The window needs `lookback + 1` rows, and the trend test needs `N + delay + 1` rows (the previous evaluation needs a full SMA window too). Provide more history or shorten the window. The run never shortens the window for you.

### "Error: Realized volatility is exactly zero ..."

Every return in the window is identical, which usually means a frozen or stale price series. The tool refuses to cap the result and carry on. Check the data.

### "Error: --target-vol 20 is above 3: did you enter a percentage?"

Enter decimals: 20% is `0.20`. Position Sizer takes percentages for `--risk-pct`, which is an easy source of confusion.

### "Error: Dates must be ascending ..." or "Duplicate date ..."

The tool never sorts or de-duplicates. Fix the file.

### "Error: ... must be finite and > 0; got ... on YYYY-MM-DD"

A price is empty, `nan`, infinite, zero or negative. The tool does not fill gaps with zero. Correct the row it names.

### "Error: Missing calendar days in a 365-day series"

`--asset-class crypto` requires consecutive calendar days. Fill the missing day in your data, or raise `--max-gap-days` if a gap is genuinely acceptable for your series.

### The report warns that the posted target depends on the CSV start date

You did not pass `--posted-target`, so the band state was replayed from the file. Pass the value from your own record.

### A rebalance is not indicated although my holding is far from the target

In `posted-target` mode trades follow target updates, not the gap to your holding. The report warns when the gap exceeds the band. Use `--band-mode holdings` if you want the gap to decide.

### Required argument missing

`--prices-csv`, `--lookback`, `--periods-per-year`, `--target-vol`, `--cap`, `--band` and `--band-mode` have no defaults. The script prints `Error:` on stderr and exits with code 1.

---

## 10. Reference

### CLI Arguments

This table covers `single` and `portfolio`. Use the arguments in example 10 for `asymmetric`.

| Argument | Required | Default | Description |
|----------|----------|---------|-------------|
| `--prices-csv` | Yes | -- | Price CSV (wide CSV in portfolio mode). A relative path missing in the current directory is looked up only as the bundled sample under the skill's `assets/` directory (symlinks resolved; recorded as `input_provenance.resolved_from: bundled_assets`) |
| `--lookback` | Yes | -- | Number of returns in the volatility window, at least 2 |
| `--periods-per-year` | Yes | -- | Annualization periods, such as 252 or 365 |
| `--target-vol` | Yes | -- | Target annualized volatility as a decimal; values above 3 are rejected |
| `--cap` | Yes | -- | Maximum weight (total exposure in portfolio mode). Above 1.0 needs borrowing |
| `--band` | Yes | -- | No-trade band in weight points |
| `--band-mode` | Yes | -- | `posted-target` or `holdings` |
| `--date-column` | No | `date` | Date column name |
| `--price-column` | No | `close` | Price column (single only) |
| `--as-of` | No | last row | Use rows dated on or before this ISO date |
| `--asset-class` | No | `equity` | `equity` or `crypto`; changes only the date-gap check |
| `--max-gap-days` | No | 5 equity, 1 crypto | Date-gap threshold in calendar days |
| `--price-adjustment` | No | `unknown` | `declared-adjusted`, `declared-unadjusted` or `unknown` |
| `--account-equity` | No | -- | Account equity for quantities |
| `--fractional` | No | off | Allow fractional quantities |
| `--share-precision` | No | `4` | Decimals for `--fractional`, 0-8 |
| `--output-dir` | No | `reports/` | Output directory |
| `--posted-target` | No | -- | Your recorded posted target (single) |
| `--current-weight` | No | -- | Current weight, at least 0 (single; required for `holdings`) |
| `--reference-price` | No | last close | Price for quantity (single) |
| `--trend-sma`, `--trend-multiplier` | No | -- | Trend multiplier, `0 < M <= 1`; given together (single) |
| `--trend-delay-sessions` | No | `0` | Delay the trend test by this many rows (single) |
| `--post-band-multiplier` | No | -- | Multiplier after the band, `0 < M2 <= 1` (single) |
| `--leverage-factor` | No | -- | Reference-only exposure multiple (single) |
| `--weights` | Yes (portfolio) | -- | `SYM=w,...`, long-only, summing to 1 within 1e-6 |
| `--holdings` | No | -- | `SYM=w,...` current weights for every asset (portfolio) |
| `--posted-scale` | No | -- | Your recorded posted scale `k` (portfolio) |

### Formulas

- Simple return `C_i / C_{i-1} - 1`; volatility `stdev(last L returns, ddof=1) x sqrt(P)`.
- `raw = target_vol / vol`; `capped = min(raw, cap)`; band update only if `|capped - posted| > band + 1e-9`.
- `final = posted x (M if weak else 1) x M2`, with `weak` meaning close at or below the SMA that includes the signal-date close.
- Portfolio: `sigma_p = sqrt(w' Sigma w) x sqrt(P)` with fixed weights and sample covariance; `k = min(target_vol / sigma_p, cap)`; target weights `w_i x k_posted`; cash `1 - sum`.
- Quantity `(final - current) x equity / price`, rounded toward zero.

The tolerance of `1e-9` in the band comparison means a move of exactly the band width does not update, even though `1.10 - 1.00` is `0.10000000000000009` in binary floating point. The research reference used to check the arithmetic (`fwd_core.py::posted_step`, supplied separately by the skill requester and not part of this repository) has no tolerance, so the two differ only at that boundary.

### Sources

| Statement | Where it comes from |
|-----------|---------------------|
| Formulas, golden cases and the 401-row parity table | `skills/volatility-target-sizer/references/methodology.md`; `skills/volatility-target-sizer/scripts/tests/fixtures/golden_cases.json` and `parity_expected.csv` (synthetic data) |
| Floor-toward-zero and `--fractional --share-precision` | `skills/position-sizer/scripts/position_sizer.py`, `floor_share_quantity` |
| The 0.10% to 0.40% daily table is a different quantity | `skills/stanley-druckenmiller-investment/scripts/allocation_engine.py`, `daily_vol_target` |

The parity test shows that the formulas were implemented as written. It says nothing about whether any parameter value is suitable.

### Limitations

- No transaction costs, slippage, taxes or borrowing interest.
- Closing prices only; no intraday information.
- `--price-column` must be a closing-price column; `open`, `high` and `low` are rejected. Every date string must parse as an ISO date, but duplicate and ordering checks and price validation apply only to rows on or before `--as-of`, so a malformed price or a duplicate date after that cutoff cannot change the result. Duplicate column names in the header (after trimming) are an error.
- In portfolio mode every non-blank selected price is validated before the common-date join; only rows with a blank selected price are dropped.
- `--posted-target` and `--posted-scale` must not exceed `--cap`; otherwise the run fails.
- Past volatility does not bound later volatility, and a gap shows up in the target only at the next close.
- Daily-reset leveraged products do not follow a fixed multiple of their underlying.
- Long-only; no futures, shorts or options.
- Prices must be adjusted; the tool cannot check.
