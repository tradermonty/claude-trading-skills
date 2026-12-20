# Market Status Cap Overlay — Point-in-Time Replay and Sensitivity (issue #926)

This reference records how the market-status cap overlay in
`calculate_exposure.py` behaved on historical index data and how sensitive its
output is to the cap constants. The caps stay **uncalibrated** IBD-inspired
heuristics. This replay is descriptive evidence about the current constants; it
does not calibrate a probability, and changing the defaults is a separate
decision.

## Method

- **Inputs:** locally fetched daily bars for `^GSPC` and `^IXIC` from the FMP stable
  `historical-price-eod/full` endpoint (fetched 2026-12-20, 2018-01-02 through
  2026-12-18, 2,254 sessions each). The local filenames, SHA-256 hashes and regime
  definitions live in [`examples/exposure-overlay-replay/`](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/exposure-overlay-replay/manifest.json).
- **Point-in-time replay:** the ftd-detector rally state machine replays one
  bar at a time with default parameters (`resolve_parameters({})`). Each
  session is scored with only the bars up to and including that session; the
  combined `market_status` mirrors `get_market_state`, and
  `days_since_ftd` comes from `assess_lifecycle` on the prefix ending at that
  session. Sampled sessions matched the real `get_market_state` +
  `assess_post_ftd_health` output (state, status and FTD age). The maximum FTD
  age in the window is 151 sessions, inside the live CLI's 500-session fetch.
- **Overlay application:** `apply_market_status_overlay` runs with baseline
  ceiling 100% and recommendation `NEW_ENTRY_ALLOWED`, so the overlay cap
  directly determines the ceiling and a correction changes the recommendation.
- **Window:** 2018-02-02 through 2026-12-18 (2,232 sessions). The first 22
  sessions (2018-01-02..2018-02-01) are state-machine warm-up and excluded.
- **Forward outcomes:** S&P 500 closes only. For each session and horizon
  (20 and 40 sessions): forward return `close[t+h]/close[t] - 1` and the worst
  close in `t+1..t+h` relative to `close[t]`. A drawdown event is a worst close
  of -10% or lower. Outcomes are descriptive and never feed the replay;
  sessions without a full horizon are reported as pending.
- **Sensitivity:** each cap constant is perturbed by ±10 points and each age
  bound by ±5 sessions; the resulting ceiling and recommendation are compared
  with the default constants on every session. Constants are restored after
  each variant.

### Reproduction

Follow the [repository reproduction instructions](https://github.com/tradermonty/claude-trading-skills/tree/main/examples/exposure-overlay-replay#readme)
to fetch both indices locally using your own FMP access and verify the
published results offline. The input CSVs are excluded from version control.

The full results are in
[`examples/exposure-overlay-replay/results.json`](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/exposure-overlay-replay/results.json)
and the rendered tables in
[`examples/exposure-overlay-replay/summary.md`](https://github.com/tradermonty/claude-trading-skills/blob/main/examples/exposure-overlay-replay/summary.md).

## Results (default constants)

Over the 2,232 sessions the overlay lowered the baseline ceiling on every
session; the recommendation changed from `NEW_ENTRY_ALLOWED` to `REDUCE_ONLY`
on 387 sessions (17.3%, the `market_in_correction` sessions).

| Combined status | Sessions | Cap band | Sessions |
|---|---:|---|---:|
| `confirmed_uptrend` | 1,527 | 20% | 406 |
| `uptrend_under_pressure` | 318 | 40% | 206 |
| `market_in_correction` | 387 | 60% | 416 |
| | | 80% | 1,204 |

Forward outcomes by applied cap band (S&P 500):

| Cap band | Horizon | n | Mean return | Median return | Mean worst close | Median worst close | -10% event rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| 20% | 20 | 400 | +2.40% | +3.20% | -3.46% | -2.20% | 8.8% |
| 20% | 40 | 387 | +4.88% | +5.43% | -4.56% | -2.76% | 17.6% |
| 40% | 20 | 192 | +1.51% | +2.21% | -2.76% | -1.58% | 5.7% |
| 40% | 40 | 190 | +2.88% | +3.32% | -3.89% | -2.56% | 13.2% |
| 60% | 20 | 416 | +0.55% | +1.85% | -2.87% | -1.93% | 4.3% |
| 60% | 40 | 411 | +1.73% | +2.80% | -3.72% | -2.65% | 10.2% |
| 80% | 20 | 1,204 | +0.62% | +1.31% | -2.33% | -1.49% | 1.7% |
| 80% | 40 | 1,204 | +1.12% | +2.30% | -3.81% | -2.33% | 7.2% |

The 20% correction band had the highest forward returns and the highest -10%
event rate in this window: the state machine identifies a correction after
much of the decline has already happened, so the band does not separate
forward risk cleanly. This is an observation about overlapping, unadjusted
windows, not a probability model.

### Regimes

| Regime | Sessions | Status counts | Recommendation changed vs baseline | Cap counts |
|---|---:|---|---:|---|
| `normal_uptrend` (2023-01-03..2024-12-31) | 502 | confirmed=384, correction=47, pressure=71 | 47 | 20=49, 40=40, 60=87, 80=326 |
| `sharp_drawdown` (2020-02-19..2020-03-23) | 24 | confirmed=3, correction=18, pressure=3 | 18 | 20=18, 60=3, 80=3 |
| `failed_rally` (2022-01-03..2022-10-12) | 196 | confirmed=76, correction=81, pressure=39 | 81 | 20=85, 40=34, 60=45, 80=32 |
| `v_shaped_recovery` (2020-03-24..2020-08-31) | 112 | confirmed=104, correction=7, pressure=1 | 7 | 20=7, 40=6, 60=9, 80=90 |
| `shortened_sessions` (early-close sessions and the session after each) | 38 | confirmed=30, correction=3, pressure=5 | 3 | 20=3, 40=3, 60=3, 80=29 |

The regime windows are fixed case-study periods chosen before running the
replay; they are not a random sample. The 19 early-close sessions in the input
(2018-07-03 through 2026-11-27) and their following sessions form the shortened
sessions regime.

## Sensitivity

Perturbing the constants changes the **ceiling** often but the
**recommendation** never in this window (the recommendation only changes on a
correction, which every variant still classifies as a correction). The
constants with the largest effect on the ceiling:

| Constant | Default | Perturbation | Sessions with changed ceiling |
|---|---:|---|---:|
| `FTD_MATURE_CAP` | 80 | ±10 | 1,135 (50.9%) |
| `PRESSURE_BAND_PCT` | 20 | -10 / +10 | 318 (14.3%) / 299 (13.4%) |
| `UPTREND_RESUMED_CAP` | 80 | ±10 | 294 (13.2%) |
| `FTD_AGE_CAPS[1][1]` (mid cap) | 60 | ±10 | 265 (11.9%) |
| `FTD_AGE_CAPS[0][0]` (first age bound) | 5 | -5 / +5 | 151 (6.8%) / 139 (6.2%) |
| `STATUS_CAP_CORRECTION` | 20 | ±10 | 387 (17.3%) |
| `FTD_UNKNOWN_AGE_CAP` | 60 | ±10 | 0 (0.0%) |
| `PRESSURE_CAP_FLOOR` | 20 | -10 / +10 | 0 / 19 (0.9%) |

The full per-variant and per-regime table is in
`examples/exposure-overlay-replay/results.json` (`sensitivity`).

## What the caps do and do not claim

- They cap the composite exposure ceiling and, in a correction, downgrade
  `NEW_ENTRY_ALLOWED` to `REDUCE_ONLY`; they do not touch the composite score.
- They are uncalibrated heuristics. This replay shows how often each constant
  changes the ceiling on index history; it does not establish that any cap
  band is a probability of a market top or a validated forward-risk estimate.
- Index-only evidence. Do not generalize these bands to SPY or QQQ without
  checking the distribution-day base rates in issue #676.
- Overlapping 20/40-session windows are not independent observations; the
  forward statistics are descriptive.
- Changing the default constants remains a separate maintainer decision; the
  "uncalibrated" label stays until calibration evidence exists.
