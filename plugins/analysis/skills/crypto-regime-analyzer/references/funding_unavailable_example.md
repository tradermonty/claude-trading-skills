# Worked example: funding unavailable, outside rates kept out

A reader of the daily composite can see a missing funding component next to
rates that look related in another dashboard. This example shows why those
observations cannot fill the missing input. It uses invented values and runs
entirely offline. It does not change the scorer.

## 1. Start from a degraded offline snapshot

Save this as `snapshot.json`. The funding batch is empty, which is the
schema's way of saying the Binance batch did not arrive:

```json
{
  "as_of": "2026-07-01T00:00:00Z",
  "series": {
    "BTC": [45000.0, 45210.5]
  },
  "dominance_series": [],
  "funding": {}
}
```

Run the analyzer offline and keep both reports:

```bash
python3 crypto_regime_analyzer.py --input-json snapshot.json --output-dir reports/
```

That writes `reports/crypto_regime.json` and `reports/crypto_regime.md`.

## 2. Read the status into a short audit note

From `crypto_regime.json`, copy three things and change nothing else:

- `components.funding.data_available` — `false` for an empty batch, because the
  component needs the latest 8h rate of at least two tracked USDT perps.
- `composite.effective_weights` — the `funding` key is absent. Its 15% weight
  is redistributed across the components that did have data.
- `composite.score` and `composite.zone` — quote them as reported. Do not
  recompute them.

The note should say "funding unavailable" in those words.

## 3. Classify the two outside observations

A reviewer may be offered figures from elsewhere. Neither one supplies the
missing multi-asset batch:

| Observation (invented) | What it actually measures | Why it stays out |
| --- | --- | --- |
| One venue's hourly BTC perpetual funding, `+0.012%` per hour | A single symbol on a single venue, quoted per hour | The component averages 8h rates across at least two tracked USDT perps. One symbol, one venue, and a different interval cannot stand in for that batch. |
| An annualized USDC supply rate, `4.80%` a year | What lenders earn for supplying a stablecoin | A lending yield is not a perpetual funding rate, so it is not an input to this component. |

## 4. Stop for a human check

Before the note is filed, a person confirms both of these:

- The note still says "funding unavailable".
- Neither outside figure was written into `crypto_regime.json`, and both
  `composite.score` and `composite.zone` are exactly what the analyzer reported.

Stop there. Do not estimate the missing rates, and do not rerun the scorer.
