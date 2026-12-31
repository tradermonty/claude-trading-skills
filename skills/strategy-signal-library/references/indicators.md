# Daily indicator conventions

For decision index `t`, set `s = t - lag_bars` on the supplied session grid. Let `n` be `lookback_bars`. All bounds below are inclusive. Prices use the panel's declared basis throughout. The raw operand `close` uses session `t`.

| Card | Source sessions | Calculation |
|---|---|---|
| `I-RETURN` | `s-n` through `s` | Simple return `(close[s] - close[s-n]) / close[s-n]` as a fraction. Require every intervening session. |
| `I-SMA` | `s-n+1` through `s` | Mean of the n closes, including the completed close at s. |
| `I-DONCHIAN` | `s-n` through `s-1` | Choose `prior_high` for the maximum high or `prior_low` for the minimum low. The bar at s cannot change its own boundary. |
| `I-VOLUME-RATIO` | `s-n` through `s` | Volume at s divided by mean volume over the preceding n sessions. A zero numerator with a positive baseline gives zero. |
| `I-RV` | `s-n` through `s` | Sample standard deviation of the n consecutive simple returns (`ddof = 1`, n at least 2). For `realized_vol_annual`, multiply by the square root of the declared `annualization_observations`. This approximation assumes variance scales with time. |
| `I-RSI` | Start of current consecutive run through `s` | Use the Wilder calculation below. Include every price since the seed in the availability check. |

## Wilder RSI

For each close change, take its positive part as gain and the positive part of its negative as loss. Initialize G and L from the first n changes' mean gains and losses. For each subsequent change, update each mean as `((n - 1) * previous + current) / n`. Report `100 * G / (G + L)`, with 50 when both means are zero. Gains alone give 100 and losses alone give 0.

The seed ratio uses summed gains and losses because the common divisor cancels. For n greater than one, an unchanged close decays both means equally and preserves the previous RSI exactly. With n equal to one, an unchanged close resets both means to zero and gives 50.

Set `burn_in_bars` explicitly. A value of zero permits the seed after n + 1 closes. A value of two requires two more recursive updates before the first result. At each decision, a missing or still unpublished close breaks the run. Seed again and apply the full burn-in using consecutive closes available after that gap. When a delayed close becomes available, rebuild the joined history for that decision and subsequent decisions. Keep earlier values and crossings frozen.

## What was knowable

The decision at t can use only observations published by its own cutoff, including exact equality. A late bar can enter a later calculation once published. Earlier rows keep their original states. For instance, a prior high can be available before today's close arrives, while a comparison between the two remains unknown.

A missing value carries a reason. `WARM_UP` means the grid does not yet span the required history. `MISSING_SESSION` means a scheduled input is absent. `LATE_INPUT` means at least one required bar arrived after the cutoff. `ZERO_DENOMINATOR` marks an empty volume baseline and `NONFINITE_RESULT` marks a numerical failure. Never replace a missing value with a zero or treat an unknown condition as false.

## Lookahead example

From the repository root, run the integration test in the development environment.

```bash
python -m pytest skills/strategy-signal-library/scripts/tests/test_sig_lookahead.py -q
```

The test uses the fictional five closes in the lookahead-bias-tester example. At the third and fourth decisions it removes future prices, then replaces them with seeded noise in separate runs. It rebuilds the three-session SMA and checks that the close, mean, source windows, publication times and “close above mean” states through each cutoff are unchanged. The first two comparisons stay unknown. Each perturbation must also change later observations so an ineffective test cannot pass.
