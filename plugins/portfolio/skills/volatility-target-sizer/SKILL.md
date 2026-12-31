---
name: volatility-target-sizer
description: Compute a volatility-targeted holding weight and the trade quantity needed to reach it, from a user-supplied price CSV. Pure sizing arithmetic (realized volatility, target weight, cap, no-trade band, optional trend multiplier, multi-asset portfolio volatility); not a trading signal. Use when the user asks how much to hold to keep volatility near a chosen target, how to size a 2x ETF, BTC or a multi-asset mix by volatility, or what trade is needed to rebalance. For research, compare benchmark-led increases and strategy NAV-led cuts without generating orders.
---

# Volatility Target Sizer

## Overview

Convert a price history into a holding weight that targets a chosen annualized volatility, then convert the weight gap into a trade quantity. The calculation is arithmetic on a user-supplied CSV: realized volatility, a raw target weight (`target_vol / realized_vol`), a user-chosen cap, a no-trade band, an optional trend multiplier, and the quantity needed to move from the current holding to the final target.

This skill performs holding-weight arithmetic. It makes no buy or sell recommendation and no claim about returns, drawdowns, or any other result of using it. Target volatility, cap, band, lookback and periods per year are chosen by the user. Any number shown as an example below is illustrative; it is not a recommended value and has not been validated.

Choose one mode.

- `single`: one asset, from a two-column CSV (date, adjusted close).
- `portfolio`: fixed user-supplied weights across several assets, scaled by the realized volatility of the weighted portfolio, from a wide CSV (date, one column per asset).
- `asymmetric` compares two dated series at one cutoff for research. It returns weights only.

## When to Use

- The user asks how much of an asset to hold so that realized volatility stays near a chosen level.
- The user wants the share quantity needed to move from a current weight to the volatility-targeted weight.
- The user wants to size a 2x ETF, a crypto asset (365-day year), or a fixed-weight multi-asset mix by volatility.
- The user wants to see how a cap, a band, or a trend multiplier changes the final weight.

## When NOT to Use

- The user wants a buy or sell signal, a stock pick, or an "optimal" target volatility, cap, band or window. Those inputs belong to the user; this skill does not propose them.
- The user wants to test or compare strategies historically. Use `backtest-expert`; this skill has no backtest engine, no profit-and-loss calculation and no performance statistics.
- The user wants stop-distance risk sizing for a single trade. Use `position-sizer`.
- The user wants futures contracts, shorts, or options. Not supported in v1.
- The user wants prices fetched. v1 reads only a CSV; it does not call any API.

## Prerequisites

- No API keys. No network access.
- Python 3.9+ with the standard library only.
- A price CSV with a header row. Use split- and dividend-adjusted closing prices. The tool cannot tell whether prices are adjusted, so the user declares it with `--price-adjustment`. If it is omitted the value is `unknown` and the report carries a warning.
- A relative `--prices-csv` path that does not exist in the current directory is looked up only as the bundled sample: it must resolve, after symlinks are followed, to a file inside this skill's `assets/` directory (for example `skills/volatility-target-sizer/assets/sample_prices_synthetic.csv`). Nothing else in the skill, and nothing outside it, is reachable this way. When it is used, `input_provenance.resolved_from` is `bundled_assets`; otherwise it is `path`.

## Asymmetric research

Use this optional mode when the user wants to study separate volatility sources for increases and reductions. Ask for the inputs below before running it. Keep the parameters fixed at the cutoff. Do not tune them on subsequent returns.

- Benchmark CSV with `date,close` and split- and dividend-adjusted closes.
- Strategy CSV with `date,nav`. Choose `--nav-basis unitized` if deposits and withdrawals have already been neutralized in per-unit NAV, or `no-external-flows` if there were none. Stop if neither applies.
- Two lookbacks in returns and two annual volatility targets, a common annualization factor, a cap, a band and a previous posted weight between zero and the cap.
- The shared closing date and the next session's opening timestamp with its UTC offset, from the user's trading calendar.

The following example uses fictional inputs. See `references/methodology.md` for hand calculations.

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py asymmetric \
  --benchmark-csv benchmark.csv --strategy-csv strategy.csv --nav-basis unitized \
  --as-of 2026-03-02 --next-open 2026-03-03T09:30:00-05:00 \
  --prior-weight 0.60 --benchmark-lookback 2 --strategy-lookback 2 \
  --benchmark-target-vol 0.08 --strategy-target-vol 0.08 \
  --periods-per-year 2 --cap 1 --band 0.05 --output-dir reports/
```

Both histories must have identical ascending, unique dates through the cutoff, including the cutoff. A gap over five calendar days in either window stops the run. Use `--max-gap-days` to specify a different limit. No market calendar is fetched. Levels must be positive and finite, with no thousands separators. Neither series can substitute for missing or undefined volatility in the other.

Read the `volatility_target_sizer_asymmetric_<signal date>.json` and `.md` reports. Explain each observation window, the common next open and the two same-date symmetric weights. Both candidates apply the cap before testing the band against the previous weight. Use the strategy for reductions and the benchmark for increases. A qualifying reduction wins a conflict. Keep the previous weight if neither direction qualifies. Report the branch, reason and any warnings. No order or share quantity is generated.

## Workflow for single and portfolio modes

### Step 1: Ask the user for every parameter

Ask for each of the following and do not fill any in on the user's behalf:

- Target annualized volatility as a decimal (20% is `0.20`).
- Cap on the weight (`1.0` means no borrowing; above `1.0` requires borrowing).
- Band in weight points (decimal).
- Lookback in number of returns, and periods per year (for example 252 for daily equities, 365 for daily crypto).
- Band mode: `posted-target` (trade when the posted target updates) or `holdings` (trade when the target differs from actual holdings by more than the band).
- Whether prices are adjusted, current weight and account equity (for quantities), and any trend or post-band multiplier.
- Whether the user has a recorded posted target from a previous run. If so, pass it with `--posted-target`.

### Step 2: Run the script

The example values below are illustrative only. They are not recommendations and have not been validated.

<!-- exec: offline ci -->
```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv skills/volatility-target-sizer/assets/sample_prices_synthetic.csv \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --price-adjustment declared-adjusted \
  --current-weight 0.8 --account-equity 100000 \
  --output-dir reports/
```

The sample file is synthetic. It is not the price history of any real instrument.

Trend multiplier and post-band multiplier (illustrative values):

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.5 --band 0.10 --band-mode posted-target \
  --trend-sma 200 --trend-multiplier 0.5 --post-band-multiplier 0.9 \
  --output-dir reports/
```

A 2x ETF (volatility is measured on the ETF's own prices; the cap is the user's choice; illustrative values):

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv etf_prices.csv --lookback 20 --periods-per-year 252 \
  --target-vol 0.20 --cap 1.0 --band 0.10 --band-mode posted-target \
  --leverage-factor 2 --output-dir reports/
```

A crypto series with a 365-day year; a missing calendar day is an error (illustrative values):

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py single \
  --prices-csv btc_prices.csv --lookback 30 --periods-per-year 365 \
  --asset-class crypto --target-vol 0.40 --cap 1.0 --band 0.10 \
  --band-mode holdings --current-weight 0.5 --account-equity 50000 \
  --output-dir reports/
```

A fixed-weight portfolio from a wide CSV (illustrative values):

```bash
python3 skills/volatility-target-sizer/scripts/volatility_target_sizer.py portfolio \
  --prices-csv wide_prices.csv --weights SPY=0.6,TLT=0.4 \
  --lookback 20 --periods-per-year 252 \
  --target-vol 0.10 --cap 1.0 --band 0.05 --band-mode posted-target \
  --holdings SPY=0.55,TLT=0.30 --account-equity 100000 \
  --output-dir reports/
```

### Step 3: Explain the result

Report, in this order:

1. The input values the user supplied. State that all of them are the user's inputs.
2. Realized annualized volatility over the window.
3. The stage table: raw target, after cap, posted target, trend multiplier, post-band multiplier, final target weight, cash weight.
4. Whether the band triggered, and which band state origin applies.
5. The rebalance decision and the trade quantity (rounded toward zero), with the execution convention: signal at the close of the signal date, execution at the next session open.
6. Every warning in the report.

Do not describe the result as good, bad, attractive, or protective. Do not predict outcomes.

## Method in Brief

Details and sources are in `references/methodology.md`.

- Simple returns `r_i = C_i / C_{i-1} - 1`. Annualized realized volatility is the sample standard deviation (ddof=1) of the last `lookback` returns times `sqrt(periods_per_year)`.
- Raw target `= target_vol / realized_vol`. The cap is applied first: `capped = min(raw, cap)`.
- Band (`posted-target` mode): the posted target updates only if `|capped - posted_previous| > band + 1e-9`. The first finite value initializes it. The strict inequality and the 1e-9 tolerance mean a move of exactly the band width does not update, even when binary floating point gives `1.10 - 1.00 = 0.10000000000000009`. The research reference this was checked against (`fwd_core.py::posted_step`, supplied separately by the skill requester and not part of this repository) has no tolerance, so the two differ only at the exact boundary.
- Trend multiplier (optional): if the close is at or below its simple moving average (including the signal-date close), the posted target is multiplied by `M` where `0 < M <= 1`. Applied after the band. `--trend-delay-sessions` delays the test.
- Post-band multiplier (optional, `0 < M2 <= 1`): applied after the band and the trend multiplier.
- Final target `= posted x (M if weak else 1) x M2`.
- Portfolio mode: fixed weights applied to the window's returns, sample covariance (ddof=1), `sigma_p = sqrt(w' Sigma w) x sqrt(P)`, scale `k = min(target_vol / sigma_p, cap)`, band on `k`, target weights `w_i x k`, cash `= 1 - sum(target weights)`.
- Trade quantity `= (final - current_weight) x account_equity / reference_price`, rounded toward zero (whole shares, or `--fractional --share-precision N`).

## State and Reuse

The skill stores nothing between runs. Every run recomputes from the CSV.

- With `--band-mode posted-target` and no `--posted-target`, the posted target is rebuilt by replaying the CSV history from its first usable row. The result depends on the CSV start date (path dependence); the report says so (`band_state.origin: replayed_from_csv`, with `replay_start_date`).
- If the user keeps their own record, pass it with `--posted-target` (single) or `--posted-scale` (portfolio). The value to pass next time is printed at the end of the Markdown report and stored as `target.posted_after` in the JSON.

## Output Format for Single and Portfolio Modes

Files are written to `--output-dir` (default `reports/`) as `volatility_target_sizer_<single|portfolio>_<signal date>.json` and `.md`. A second run for the same date adds a time suffix instead of overwriting. On any input error nothing is written, stderr shows `Error: ...`, and the exit code is 1.

JSON, single mode (`schema_version: "1.0"`); values below are placeholders, not results:

```json
{
  "schema_version": "1.0",
  "tool": "volatility-target-sizer",
  "mode": "single",
  "status": "OK",
  "disclaimer": "Sizing arithmetic only. Not a trading signal, not investment advice, no performance claim. Costs, slippage and taxes are not modelled.",
  "input_provenance": {
    "file": "prices.csv", "sha256": "...", "rows": 0,
    "first_date": "YYYY-MM-DD", "last_date": "YYYY-MM-DD",
    "price_column": "close", "resolved_from": "path|bundled_assets", "price_adjustment": "declared-adjusted|declared-unadjusted|unknown",
    "dropped_rows_after_as_of": 0
  },
  "parameters": {
    "source": "user_supplied", "target_vol": 0.0, "cap": 0.0, "band": 0.0,
    "lookback": 0, "periods_per_year": 0, "band_mode": "posted-target|holdings",
    "asset_class": "equity|crypto", "trend": null, "post_band_multiplier": null,
    "leverage_factor": null
  },
  "execution": {"convention": "signal_at_close_execute_next_open", "signal_date": "YYYY-MM-DD", "executes_on": "next_session_open"},
  "volatility": {"window_returns": 0, "window_start": "YYYY-MM-DD", "realized_annualized": 0.0},
  "target": {
    "raw_uncapped": 0.0, "capped": 0.0, "cap_binding": false,
    "posted_before": null, "posted_after": 0.0, "band_triggered": true,
    "band_state": {"origin": "replayed_from_csv|user_supplied|not_used", "replay_start_date": null},
    "trend": {"enabled": false},
    "post_band_multiplier": null,
    "final_target_weight": 0.0, "cash_weight": 0.0
  },
  "rebalance": {
    "needed": false, "rule": "band_triggered|trend_state_changed|holdings_gap|none",
    "current_weight": null, "delta_weight": null, "account_equity": null,
    "reference_price": 0.0, "side": "BUY|SELL|NONE|null",
    "trade_notional": null, "trade_quantity": null, "rounding": "toward_zero"
  },
  "implied_underlying_exposure": null,
  "warnings": []
}
```

Portfolio mode replaces `volatility` with `portfolio_vol`, `target` with `scale_k`, and adds `weights`, `target_weights`, `cash_weight` and `per_asset[]`. JSON values are not rounded; the Markdown report shows four decimals. Only the trade quantity is rounded, toward zero.

## Limitations

- Transaction costs, slippage, taxes and borrowing interest are not included.
- Fractional quantities are truncated in decimal but serialized as JSON numbers. For extremely large share counts (beyond about 15 significant digits), the printed value can differ from the truncated value in the last digit; check such results by hand.
- Closing prices only. Intraday moves are not observed. The signal is fixed at the close of the signal date and execution is assumed at the next session open; no later row is read (`--as-of` drops rows after the chosen date).
- With the trend multiplier, at least `trend_sma + trend_delay_sessions + 1` rows on or before `--as-of` are required (INSUFFICIENT_DATA otherwise), so the previous evaluation has a full SMA window. Date gaps are checked over every row the computation consumes, including the delayed SMA windows.
- `--price-column` must be a closing-price column; `open`, `high` and `low` (any case) are rejected. Every date string must parse as an ISO date, but duplicate and ordering checks and price validation apply only to rows dated on or before `--as-of`, so a malformed price or a duplicate date after that cutoff cannot change the result. Duplicate column names in the header (after trimming) are an error. In portfolio mode every non-blank selected price is validated before the common-date join; only rows with a blank selected price are dropped. `--posted-target` and `--posted-scale` must not exceed `--cap`.
- Past volatility does not determine future volatility. After a gap or a sudden move the target updates only on the following close.
- If the cap exceeds 1.0, holding the target requires borrowing. Borrowing cost, margin maintenance and forced-liquidation risk are not part of the calculation, and a warning is always printed.
- Leveraged ETFs reset daily. The weight computed from the ETF's own price history is not equal to a fixed multiple of an underlying index. `--leverage-factor L` leaves the calculation unchanged and only reports `implied_underlying_exposure = final x L` for reference.
- The posted target depends on history unless the user supplies `--posted-target`.
- Prices must be adjusted for splits and dividends. The tool cannot verify this.
- In single and portfolio modes, equity gaps longer than 5 calendar days produce a warning (market holidays are not checked); with `--asset-class crypto` any missing calendar day is an error. `--max-gap-days` changes the threshold.
- Long-only. Negative weights, shorts and futures are rejected or unsupported.
- Realized volatility of exactly zero (a frozen price series) is an error, not a capped result.

## Related Skills

- `position-sizer`: stop-distance risk sizing (fixed fractional, ATR, Kelly) for one trade. This skill has no stop; it sizes the holding from volatility.
- `stanley-druckenmiller-investment`: its `allocation_engine.py` (`daily_vol_target`) holds a table of daily portfolio-variation targets of 0.10% to 0.40%. That is a different unit and a different purpose. This skill does not use it, and none of its numbers is a default here.
- `backtest-expert`: use it to test an approach historically. This skill does not backtest.
- `drawdown-circuit-breaker`, `exit-manager`: loss and exit rules. They are independent of this skill, and no workflow connects them.

## Resources

- `scripts/volatility_target_sizer.py` runs the three CLI modes.
- `scripts/asymmetric_sizing.py` compares two volatility sources at one close.
- `scripts/vol_target_core.py`: pure arithmetic (returns, volatility, band, trend, covariance, trade quantity).
- `scripts/csv_input.py`: fail-closed CSV readers.
- `scripts/report.py`: JSON and Markdown reports.
- `references/methodology.md`: formulas, timing convention, path dependence, limitations.
- `references/parameter_guidance.md`: which questions decide each parameter; no recommended values.
- `assets/sample_prices_synthetic.csv`: synthetic prices for examples and tests.
