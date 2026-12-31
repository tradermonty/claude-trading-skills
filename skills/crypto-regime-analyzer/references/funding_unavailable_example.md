# Worked example: funding unavailable, outside rates kept out

A reader of the daily composite can see a missing funding component next to
rates that look related in another dashboard. This example shows why those
observations cannot fill the missing input. It uses invented values and runs
entirely offline. It does not change the scorer.

## 1. Generate a snapshot with only funding missing

Run these commands from the repository root. The example uses Python's
standard library to generate 365 BTC closes, 200 closes for each of five
altcoins and 31 daily dominance observations. The empty `funding` object
represents an unavailable batch.

```bash
mkdir -p reports/funding-unavailable
python3 skills/crypto-regime-analyzer/assets/examples/funding_unavailable.py > reports/funding-unavailable/snapshot.json
python3 skills/crypto-regime-analyzer/scripts/crypto_regime_analyzer.py \
  --input-json reports/funding-unavailable/snapshot.json \
  --output-dir reports/funding-unavailable
```

The directory `reports/funding-unavailable/` will contain the snapshot,
`crypto_regime.json` and `crypto_regime.md`. For an extracted skill package,
run from the directory containing `scripts/` and `assets/` and omit the
`skills/crypto-regime-analyzer/` prefix from both Python paths.

## 2. Read the status into a short audit note

From `crypto_regime.json`, copy three things and change nothing else:

- `components.funding.data_available` — `false` for an empty batch, because the
  component needs the latest 8h rate of at least two tracked USDT perps.
- `composite.effective_weights` — the `funding` key is absent. The five available
  components carry 85% of the original weight. After redistribution, BTC trend
  has weight `0.2941` instead of `0.25`.
- `composite.score` and `composite.zone` — quote them as reported. Do not
  recompute them.

For this fictional snapshot, the note should say **funding unavailable**,
score `93.2`, zone `RISK_ON`. With fewer than four components or less than
65% of the original weight, the score would be `null`, the zone `UNKNOWN`
and the effective weights empty. In that case, report the coverage gap.

## 3. Classify the two outside observations

A reviewer may be offered figures from elsewhere. Neither one supplies the
missing multi-asset batch:

| Observation (invented) | What it actually measures | Why it stays out |
| --- | --- | --- |
| One venue's hourly BTC perpetual funding, `+0.012%` per hour | A single symbol on a single venue, quoted per hour | The component averages 8h rates across at least two tracked USDT perps. One symbol and a different interval cannot stand in for that batch. |
| An annualized USDC supply rate, `4.80%` a year | What lenders earn for supplying a stablecoin | A lending yield is not a perpetual funding rate, so it is not an input to this component. |

## 4. Stop for a human check

Before the note is filed, a person confirms both of these:

- The note still says "funding unavailable".
- Neither outside figure was written into `crypto_regime.json`, and both
  `composite.score` and `composite.zone` are exactly what the analyzer reported.

Stop there. Do not estimate the missing rates, and do not rerun the scorer.
