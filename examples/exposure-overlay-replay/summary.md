# Exposure overlay point-in-time replay

- Inputs: Financial Modeling Prep (FMP) stable API `https://financialmodelingprep.com/stable/historical-price-eod/full`, fetched 2026-12-20 (^GSPC and ^IXIC)
- Window: 2018-02-02 through 2026-12-18 (2232 sessions; 22 warm-up sessions excluded)
- Baseline before the overlay: ceiling 100%, recommendation NEW_ENTRY_ALLOWED
- Forward horizons: 20, 40 sessions; drawdown event threshold -10.0%

## Default overlay distribution

- Sessions with an applied overlay: 2232 / 2232
- Ceiling lowered vs baseline: 2232 sessions; recommendation changed vs baseline: 387 sessions (17.34%)

| Status | Sessions |
|---|---|
| confirmed_uptrend | 1527 |
| market_in_correction | 387 |
| uptrend_under_pressure | 318 |

| Cap band | Sessions |
|---|---|
| 20 | 406 |
| 40 | 206 |
| 60 | 416 |
| 80 | 1204 |

## Forward outcomes per cap band (S&P 500 closes)

| Cap band | Horizon | n | Pending | Mean return | Median return | Mean worst close | Median worst close | Drawdown event rate |
|---|---|---|---|---|---|---|---|---|
| 20 | 20 | 400 | 6 | +2.40% | +3.20% | -3.46% | -2.20% | 8.8% (35) |
| 20 | 40 | 387 | 19 | +4.88% | +5.43% | -4.56% | -2.76% | 17.6% (68) |
| 40 | 20 | 192 | 14 | +1.51% | +2.21% | -2.76% | -1.58% | 5.7% (11) |
| 40 | 40 | 190 | 16 | +2.88% | +3.32% | -3.89% | -2.56% | 13.2% (25) |
| 60 | 20 | 416 | 0 | +0.55% | +1.85% | -2.87% | -1.93% | 4.3% (18) |
| 60 | 40 | 411 | 5 | +1.73% | +2.80% | -3.72% | -2.65% | 10.2% (42) |
| 80 | 20 | 1204 | 0 | +0.62% | +1.31% | -2.33% | -1.49% | 1.7% (21) |
| 80 | 40 | 1204 | 0 | +1.12% | +2.30% | -3.81% | -2.33% | 7.2% (87) |

Pending sessions lack a full forward horizon (sessions near the end of the input).

## Regimes

| Regime | Sessions | Status counts | Recommendation changed vs baseline | Cap counts |
|---|---|---|---|---|
| normal_uptrend | 502 | confirmed_uptrend=384, market_in_correction=47, uptrend_under_pressure=71 | 47 | 20=49, 40=40, 60=87, 80=326 |
| sharp_drawdown | 24 | confirmed_uptrend=3, market_in_correction=18, uptrend_under_pressure=3 | 18 | 20=18, 60=3, 80=3 |
| failed_rally | 196 | confirmed_uptrend=76, market_in_correction=81, uptrend_under_pressure=39 | 81 | 20=85, 40=34, 60=45, 80=32 |
| v_shaped_recovery | 112 | confirmed_uptrend=104, market_in_correction=7, uptrend_under_pressure=1 | 7 | 20=7, 40=6, 60=9, 80=90 |
| shortened_sessions | 38 | confirmed_uptrend=30, market_in_correction=3, uptrend_under_pressure=5 | 3 | 20=3, 40=3, 60=3, 80=29 |

## Sensitivity of the overlay outcome

| Variant | Constant | Change | Changed ceiling | Changed recommendation |
|---|---|---|---|---|
| status_cap_correction_minus10 | STATUS_CAP_CORRECTION | -10 | 387 (17.34%) | 0 (0.0%) |
| status_cap_correction_plus10 | STATUS_CAP_CORRECTION | +10 | 387 (17.34%) | 0 (0.0%) |
| ftd_age_first_bound_minus5 | FTD_AGE_CAPS[0][0] | -5 | 151 (6.77%) | 0 (0.0%) |
| ftd_age_first_bound_plus5 | FTD_AGE_CAPS[0][0] | +5 | 139 (6.23%) | 0 (0.0%) |
| ftd_age_second_bound_minus5 | FTD_AGE_CAPS[1][0] | -5 | 126 (5.65%) | 0 (0.0%) |
| ftd_age_second_bound_plus5 | FTD_AGE_CAPS[1][0] | +5 | 104 (4.66%) | 0 (0.0%) |
| ftd_age_fresh_cap_minus10 | FTD_AGE_CAPS[0][1] | -10 | 132 (5.91%) | 0 (0.0%) |
| ftd_age_fresh_cap_plus10 | FTD_AGE_CAPS[0][1] | +10 | 151 (6.77%) | 0 (0.0%) |
| ftd_age_mid_cap_minus10 | FTD_AGE_CAPS[1][1] | -10 | 265 (11.87%) | 0 (0.0%) |
| ftd_age_mid_cap_plus10 | FTD_AGE_CAPS[1][1] | +10 | 265 (11.87%) | 0 (0.0%) |
| ftd_mature_cap_minus10 | FTD_MATURE_CAP | -10 | 1135 (50.85%) | 0 (0.0%) |
| ftd_mature_cap_plus10 | FTD_MATURE_CAP | +10 | 1135 (50.85%) | 0 (0.0%) |
| ftd_unknown_age_cap_minus10 | FTD_UNKNOWN_AGE_CAP | -10 | 0 (0.0%) | 0 (0.0%) |
| ftd_unknown_age_cap_plus10 | FTD_UNKNOWN_AGE_CAP | +10 | 0 (0.0%) | 0 (0.0%) |
| uptrend_resumed_cap_minus10 | UPTREND_RESUMED_CAP | -10 | 294 (13.17%) | 0 (0.0%) |
| uptrend_resumed_cap_plus10 | UPTREND_RESUMED_CAP | +10 | 294 (13.17%) | 0 (0.0%) |
| pressure_band_pct_minus10 | PRESSURE_BAND_PCT | -10 | 318 (14.25%) | 0 (0.0%) |
| pressure_band_pct_plus10 | PRESSURE_BAND_PCT | +10 | 299 (13.4%) | 0 (0.0%) |
| pressure_cap_floor_minus10 | PRESSURE_CAP_FLOOR | -10 | 0 (0.0%) | 0 (0.0%) |
| pressure_cap_floor_plus10 | PRESSURE_CAP_FLOOR | +10 | 19 (0.85%) | 0 (0.0%) |

## Notes

- Each session is replayed with only the bars up to that session; forward outcomes are descriptive and never feed the replay.
- The caps remain uncalibrated IBD-inspired heuristics. This replay describes how the current constants behave on index history; it does not calibrate a probability or change the defaults.
- Index results are not generalized to ETFs; compare the distribution-day base rates in #676 before applying these bands to SPY or QQQ.
