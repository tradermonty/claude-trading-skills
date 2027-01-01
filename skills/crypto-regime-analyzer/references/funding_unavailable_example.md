# Worked examples: funding unavailable

Both offline snapshots have an empty `funding` object. To tell whether the
scorer redistributed the missing weight, check how many components remain
and how much of the **original** model weight they represent. Both minimums
must hold: **at least four components and at least 65% of the weight**.

| Fictional snapshot | Available | Original weight | Effective weights | Score | Zone |
| --- | ---: | ---: | --- | ---: | --- |
| A. Only funding missing | 5/6 | 85% | Five weights, normalized | `93.2` | `RISK_ON` |
| B. Two BTC closes, no other data | 0/6 | 0% | `{}` | `null` | `UNKNOWN` |

## 1. Run both snapshots offline

Run from the repository root. For an extracted package, run from the directory
containing `scripts/` and `assets/` and omit the `skills/crypto-regime-analyzer/`
prefix in both examples. Each run writes `crypto_regime.json` and
`crypto_regime.md` to its own directory.

### A. Only funding missing

The generator creates 365 daily BTC closes, 200 closes for each of five
altcoins and 31 daily dominance observations. No external rates are used.

```bash
mkdir -p reports/funding-unavailable
python3 skills/crypto-regime-analyzer/assets/examples/funding_unavailable.py > reports/funding-unavailable/snapshot.json
python3 skills/crypto-regime-analyzer/scripts/crypto_regime_analyzer.py \
  --input-json reports/funding-unavailable/snapshot.json \
  --output-dir reports/funding-unavailable
```

### B. Insufficient coverage

The original two-close input is saved in `assets/examples/insufficient_coverage.json`.
It contains only `BTC: [45000.0, 45210.5]` in `series`, with no dominance
observations or funding rates. The CLI accepts the file, but none of the
six components has enough data to contribute.

```bash
python3 skills/crypto-regime-analyzer/scripts/crypto_regime_analyzer.py \
  --input-json skills/crypto-regime-analyzer/assets/examples/insufficient_coverage.json \
  --output-dir reports/insufficient-coverage
```

## 2. Copy the result into a short audit note

In both reports, `components.funding.data_available` is `false`. The component
needs the latest 8h rate for at least two tracked USDT perpetual contracts.
The absence of a `funding` key in `composite.effective_weights` alone does
not establish that redistribution took place.

- **A — funding unavailable.** Five components retain 85% of the original
  weight. The scorer redistributes the missing 15% proportionally. For example,
  BTC trend goes from `0.25` to `0.2941`. Record `93.2` and `RISK_ON`.
- **B — funding unavailable, insufficient coverage.** Record `0/6` and `0%`.
  No weights are redistributed. Preserve `score: null`, `zone: UNKNOWN` and
  `effective_weights: {}`. A missing score must stay null.

Use `composite.components_available`, `composite.available_weight`,
`composite.effective_weights`, `composite.score` and `composite.zone` from
the JSON. The Markdown component table displays the original model weights.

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
