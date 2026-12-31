# Methodology: Volatility Target Sizer

This document states the arithmetic the skill performs and the conventions it follows. It does not claim any outcome from using the arithmetic. Every parameter is a user input. Numbers that appear below as examples are illustrative; they are not recommended and not validated.

## 1. Definitions

- Input: closing prices `C_0 ... C_T` in ascending date order. The signal date is the date of the last row used (`t = T`), after any `--as-of` truncation.
- Simple return: `r_i = C_i / C_{i-1} - 1`.
- Realized annualized volatility: `sigma_t = stdev(r_{t-L+1..t}, ddof=1) x sqrt(P)`, where `L` is `--lookback` (number of returns) and `P` is `--periods-per-year`.
- Raw target: `raw_t = target_vol / sigma_t`.
- Capped target: `capped_t = min(raw_t, cap)`. The cap is applied before the band.
- `cap_binding` is true when `raw_t > cap`.

The standard deviation uses a two-pass sum with `math.fsum`. A window whose returns are all equal has standard deviation exactly zero and is rejected (section 6).

## 2. Band (posted target)

State: the posted target `posted`. The first usable value initializes it.

```
if posted is None or |capped_t - posted| > band + 1e-9:
    posted = capped_t
```

The inequality is strict, and a tolerance of `1e-9` is added. In binary floating point `1.10 - 1.00 = 0.10000000000000009`, which would exceed a band of `0.10` and trigger an update that the decimal arithmetic does not. With the tolerance a move of exactly the band width does not update. The research reference implementation used to check this arithmetic (`fwd_core.py::posted_step` and `vendor_v2/signals_v2.py::s8_posted`, supplied separately by the skill requester; not part of this repository) has no tolerance, so the two differ only at the exact boundary. The regression test is `test_g5_boundary_differs_from_reference_by_design` in `scripts/tests/test_band.py`.

While the capped target sits at the cap, `capped` never changes, so the band never triggers.

### Band mode

- `posted-target`: a rebalance is indicated when the posted target updated at the signal date, or when the trend state changed the final target between the previous row and the signal row. The quantity is computed from `final - current_weight` only when a rebalance is indicated. If the holding differs from the final target by more than the band while no update occurred, a warning says so.
- `holdings`: the posted target is not used. The final target is `capped x multipliers`, and a rebalance is indicated when `|final - current_weight| > band + 1e-9`. `--current-weight` is required.

## 3. Path dependence of the posted target

Without `--posted-target`, the posted target is rebuilt by replaying the band over every usable row of the CSV. The same date can therefore produce different posted targets from CSVs with different start dates, because the state at the first usable row is initialized from that row. The report records `band_state.origin` (`replayed_from_csv`, `user_supplied`, or `not_used`) and, for a replay, `replay_start_date`. If the user records the posted target after each run, supplying it with `--posted-target` removes the dependence on the CSV start date. The JSON field `target.posted_after` is the value to carry forward.

The skill stores nothing between runs.

## 4. Trend multiplier and post-band multiplier

- `weak_t = (C_t <= SMA_N(C)_t)`, where the SMA is the simple average of the last `N` closes including the close of the evaluated row. No later row is used. With the trend multiplier enabled, at least `N + D + 1` rows on or before `--as-of` are required (`N` SMA window, `D` delay sessions), so that both the current and the previous evaluation have a full SMA window; otherwise the run fails with `INSUFFICIENT_DATA`; the trend test is never silently disabled.
- `--trend-delay-sessions D` evaluates the test `D` rows earlier. Rows before the first available judgement reuse the first judgement.
- `final = posted x (M if weak else 1) x M2`, with `0 < M <= 1` and `0 < M2 <= 1`. Values above 1 are rejected because they could breach the cap. Both multipliers are applied after the band; they never enter the band state.

The multiplier arithmetic is covered by `test_g6_multipliers_after_band`.

## 5. Portfolio mode

- Weights are user-supplied, long-only, finite, and sum to 1 within `1e-6`. The skill does not generate weights. Cash is not an input; it results from the scale.
- Rows are the common dates of all selected assets (inner join). A blank cell drops that row; the number of dropped rows is reported. A non-numeric, non-finite or non-positive price is an error.
- Over the last `L` returns, the weights are applied as fixed (they do not drift day by day): `sigma_p = sqrt(w' Sigma w) x sqrt(P)`, with `Sigma` the sample covariance (ddof=1).
- Scale: `raw_k = target_vol / sigma_p`, `k = min(raw_k, cap)`. The cap applies to total exposure. The band applies to `k` by the same rule as section 2, including replay and `--posted-scale`.
- Target weights are `w_i x k_posted`. Cash is `1 - sum(target weights)`; a negative cash weight means borrowing.
- In `holdings` mode a rebalance is indicated when the largest per-asset gap `|target_i - holding_i|` exceeds the band.

## 6. Failure semantics

All input problems stop the run before any file is written (exit code 1, `Error:` on stderr): non-ISO, duplicate or descending dates (the tool never sorts); missing, non-finite, zero or negative prices (never filled with zero); too few rows (`INSUFFICIENT_DATA`); a trend SMA longer than the history; `--posted-target` or `--posted-scale` above the cap; an intraday `--price-column` (`open`, `high`, `low`); malformed non-blank portfolio prices (validated before the join); `--target-vol` above 3 (a likely percentage entry); `cap <= 0`, `band < 0`, `lookback < 2`, `periods_per_year <= 0`; negative weights or holdings; realized volatility of exactly zero (`ZERO_VOLATILITY`, which usually means a frozen or stale price series).

Duplicate column names in the header (after trimming) are rejected.

Trend transitions: in `posted-target` mode a change of the final target between the previous and the current evaluation triggers a rebalance (`trend_state_changed`). Because both evaluations always have a full SMA window, a supplied `--posted-target` can never meet an undefined previous judgement. Only the internal replay of the posted state over the CSV history treats rows before the first SMA row as "not weak" (multiplier 1).

Date gaps are checked over every row the computation consumes: the volatility window and, with the trend multiplier, the current and previous SMA windows including the delay (the last `max(lookback + 1, N + D + 1)` rows when `--posted-target` is supplied, the whole history otherwise). Crypto gaps are errors there; equity gaps are warnings.

## 7. Timing

The signal is fixed at the close of the signal date. Execution is assumed at the next session open (`signal_at_close_execute_next_open`). No input row after the signal date is read (prices after `--as-of` are not validated, and duplicate or ordering problems after it are ignored; a date string that does not parse is still an error because its side of the cutoff is unknown), and no intraday value is accepted. The reference price for quantities is the last close unless `--reference-price` is given.

## 8. Quantities

`trade_notional = (final - current_weight) x account_equity` and `trade_quantity = |trade_notional| / reference_price`, rounded toward zero (decimal arithmetic). Whole shares are the default; `--fractional --share-precision N` floors to `N` decimals, as in `skills/position-sizer/scripts/position_sizer.py` (`floor_share_quantity`). A rounded quantity of zero reports side `NONE`.

## 9. Cap above 1 and borrowing

A cap above 1.0 allows a target above 100% of equity, which requires borrowing. Borrowing cost, margin maintenance requirements and forced-liquidation risk are not part of this arithmetic, and the report always carries a warning when `cap > 1`.

## 10. Leveraged ETFs

`--leverage-factor L` does not change the calculation. Volatility is measured from the prices of the product actually held, and the cap is the user's choice. The report adds `implied_underlying_exposure = final x L` for reference. A daily-reset leveraged product does not track a fixed multiple of its underlying over multiple days, so that figure is not an exposure guarantee. There is no mode that converts an underlying index's volatility into an ETF weight.

## 11. Data requirements and limits

- Prices must be adjusted for splits and dividends. The tool cannot check this; the user declares it with `--price-adjustment`, and `unknown` (the default) produces a warning.
- Crypto: `--asset-class crypto` requires consecutive calendar days; any gap is an error. The daily close convention (for example UTC midnight) and the venue are the user's responsibility, and the output marks the series as user-supplied.
- Equities: a gap over 5 calendar days is a warning. Market holidays are not checked.
- Files above 1,000,000 data rows are rejected.
- Past volatility is a statistic of the window; it does not bound later volatility.
- Transaction costs, slippage, taxes and borrowing interest are not modelled.

## 12. Sources and what they support

| Statement | Source |
|---|---|
| Sample standard deviation of simple returns times `sqrt(P)`; cap before band; band with first-value initialization; SMA multiplier after the band | Research reference supplied separately by the skill requester: `fwd_core.py::signals_from_close`, `posted_step`, `targets`; `vendor_v2/signals_v2.py::s8_posted`, `weak_trend`. Not part of this repository. |
| Golden arithmetic cases G1-G10 and a 401-row parity table | `scripts/tests/fixtures/golden_cases.json`, `scripts/tests/fixtures/parity_expected.csv` (synthetic). |
| Floor-toward-zero quantity and `--fractional --share-precision` semantics | `skills/position-sizer/scripts/position_sizer.py`, `floor_share_quantity`. |
| Daily portfolio-variation targets of 0.10% to 0.40% are a different quantity and are not used here | `skills/stanley-druckenmiller-investment/scripts/allocation_engine.py`, `daily_vol_target`. |

The parity test confirms that the formulas were implemented as written. It says nothing about whether any parameter value is appropriate.

## 13. Not claimed

This skill does not claim that targeting volatility changes returns, drawdowns, or any other outcome. Any general statement about volatility and compounding that a reader brings to it is a general explanation, not an effect of this tool.

## Asymmetric research at one close

The input series are an adjusted benchmark close and strategy NAV. Use simple
returns for each. Unitized NAV must already remove the impact of deposits and
withdrawals. A balance series is usable only if there were no external flows.
The program neither adjusts flows nor verifies the user's declaration.

Align the two series exactly through the declared close. Require the closing
date itself and at least one more level than the longer lookback. The anchor
date supplies the denominator for the first return. Reject gaps over
`--max-gap-days` (default 5) in either calculation window. A gap threshold
cannot detect every missing session. Check the exchange calendar independently.
All dates must parse so rows can be assigned to the correct side of the cutoff.
Later levels cannot affect the decision. Whole-file hashes and dropped-row
counts can change when later rows change.

Use a common prior posted weight and the sample volatility and band equations
in sections 1 and 2. Each series has its own lookback and target. Cap each raw
candidate before applying the strict band with the same prior. The resulting
weights are also the two symmetric comparisons. No multiplier or replay applies.

1. If the strategy-only weight is below the prior, take it even if the
   benchmark-only weight is above the prior.
2. Otherwise take the benchmark-only weight if it is above the prior.
3. Otherwise retain the prior, including when both move the wrong way.

This fixed priority is a research convention. The input contains no future
performance criterion. The next open is supplied as a timestamp with a UTC
offset or `Z` on a later local date. Use the exchange's local session dates
consistently. The tool does not infer the next session from a future bar or
check the timestamp against an exchange calendar.

### Hand calculations

For a small synthetic example, use two returns and two periods per year.
Series A has levels 100, 100, 110. Its returns are 0 and 0.10, so its sample
deviation is `0.10 / sqrt(2)` and its annualized volatility is 0.10. Series B
ends at 120 and gives 0.20. Series C ends at 113 and gives 0.13. Both target
volatilities are 0.08. The raw weights are 0.80, 0.40 and approximately
0.61538. Use a prior of 0.60 and a band of 0.05.

| Benchmark | Strategy | Cap | Benchmark only | Strategy only | Asymmetric | Reason |
|---|---|---:|---:|---:|---:|---|
| A | A | 1.00 | 0.80 | 0.80 | 0.80 | Increase |
| B | B | 1.00 | 0.40 | 0.40 | 0.40 | Reduction |
| A | B | 1.00 | 0.80 | 0.40 | 0.40 | Both qualify, reduction wins |
| B | A | 1.00 | 0.40 | 0.80 | 0.60 | Neither permitted direction qualifies |
| A | A | 0.70 | 0.70 | 0.70 | 0.70 | Cap binds before the band |
| A | A | 0.64 | 0.60 | 0.60 | 0.60 | Capping puts the move inside the band |
| C | C | 1.00 | 0.60 | 0.60 | 0.60 | Both moves are inside the band |

The JSON report includes `input_provenance` for both files, `execution.effective_at`,
`policy`, `candidates`, `comparisons` and `decision`. Each candidate includes its
anchor, first and last return dates, annualized volatility, raw and capped
weights, band result and symmetric weight. The decision records both eligibility
flags, any conflict, the selected branch, its reason and the final weight.
