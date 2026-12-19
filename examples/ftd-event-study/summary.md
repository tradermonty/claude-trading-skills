# Follow-through day event study

The study uses **fictional** inputs and raw prices.
Fictional inputs test the procedure only. Revised histories can contain later corrections.
All figures are descriptive. No portfolio rule, probability estimate or threshold fit is implied.

Returns start at the decision close. Drawdown uses closing prices. Breach means a later low strictly below the frozen rally low. Warning means a later close below the FTD low through the first breach. Day five is a separate sample of still-active, attributable scores, measured from that close.

Cells show percentages and, where supported, approximate 95% intervals allowing for overlapping horizons. Status refers to the mean return. Missing intervals indicate insufficient support or no variation. See results.json for all denominators, exclusions and scores.

## ^GSPC · development · 2022-01-03 to 2024-12-31

254/753 sessions usable. Excluded 499 warmup.

6 new FTDs, 40 eligible rally days, 5 prior matches. Day five — 2 no longer active, 4 scored.

| Sessions | Sample | Used/total | Censored | Missing | Return | Positive | Drawdown | Breach | Warning | Support |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 | New FTDs | 6/6 | 0 | 0 | 1.74 | 100.00 | -1.97 | 33.33 | 50.00 | insufficient_sample |
| 5 | Paired FTDs | 5/5 | 0 | 0 | 1.65 | 100.00 | -1.63 | 20.00 | 40.00 | insufficient_sample |
| 5 | Matched rallies | 5/5 | 0 | 0 | 2.46 | 100.00 | 0.00 | 0.00 | — | insufficient_sample |
| 5 | All eligible closes | 249/254 | 5 | 0 | 0.15 [-0.98, 1.27] | 76.31 [66.59, 86.02] | -2.39 [-3.32, -1.47] | — | — | descriptive |
| 5 | From day five | 4/4 | 0 | 0 | 1.86 | 100.00 | -0.42 | 0.00 | 0.00 | insufficient_sample |
| 20 | New FTDs | 6/6 | 0 | 0 | 6.80 | 100.00 | -2.86 | 33.33 | 50.00 | insufficient_sample |
| 20 | Paired FTDs | 5/5 | 0 | 0 | 6.40 | 100.00 | -2.70 | 20.00 | 40.00 | insufficient_sample |
| 20 | Matched rallies | 5/5 | 0 | 0 | 2.05 | 40.00 | -7.46 | 0.00 | — | insufficient_sample |
| 20 | All eligible closes | 234/254 | 20 | 0 | 0.37 [-1.10, 1.85] | 38.46 [27.95, 48.97] | -8.65 [-9.76, -7.53] | — | — | descriptive |
| 20 | From day five | 4/4 | 0 | 0 | -4.57 | 0.00 | -11.44 | 0.00 | 75.00 | insufficient_sample |
| 60 | New FTDs | 5/6 | 1 | 0 | -1.30 | 0.00 | -12.44 | 60.00 | 100.00 | insufficient_sample |
| 60 | Paired FTDs | 4/5 | 1 | 0 | -1.09 | 0.00 | -12.44 | 50.00 | 100.00 | insufficient_sample |
| 60 | Matched rallies | 4/5 | 1 | 0 | 0.00 | 0.00 | -12.44 | 25.00 | — | insufficient_sample |
| 60 | All eligible closes | 194/254 | 60 | 0 | -0.01 | 8.76 | -12.44 | — | — | insufficient_sample |
| 60 | From day five | 3/4 | 1 | 0 | -0.71 | 0.00 | -12.44 | 33.33 | 100.00 | insufficient_sample |

## ^GSPC · holdout · 2025-01-02 to 2025-12-31

250/250 sessions usable. Excluded none.

7 new FTDs, 49 eligible rally days, 5 prior matches. Day five — 3 no longer active, 1 right censored, 3 scored.

| Sessions | Sample | Used/total | Censored | Missing | Return | Positive | Drawdown | Breach | Warning | Support |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 | New FTDs | 6/7 | 1 | 0 | 1.74 | 100.00 | -3.05 | 50.00 | 83.33 | insufficient_sample |
| 5 | Paired FTDs | 4/5 | 1 | 0 | 1.85 | 100.00 | -2.54 | 50.00 | 75.00 | insufficient_sample |
| 5 | Matched rallies | 4/5 | 1 | 0 | 2.32 | 100.00 | 0.00 | 0.00 | — | insufficient_sample |
| 5 | All eligible closes | 245/250 | 5 | 0 | 0.21 [-0.94, 1.35] | 76.73 [66.91, 86.56] | -2.51 [-3.44, -1.58] | — | — | descriptive |
| 5 | From day five | 3/3 | 0 | 0 | 1.60 | 100.00 | -0.56 | 0.00 | 0.00 | insufficient_sample |
| 20 | New FTDs | 6/7 | 1 | 0 | 6.80 | 100.00 | -3.66 | 50.00 | 83.33 | insufficient_sample |
| 20 | Paired FTDs | 4/5 | 1 | 0 | 7.25 | 100.00 | -3.45 | 50.00 | 75.00 | insufficient_sample |
| 20 | Matched rallies | 4/5 | 1 | 0 | 7.46 | 75.00 | -3.11 | 0.00 | — | insufficient_sample |
| 20 | All eligible closes | 230/250 | 20 | 0 | 0.38 [-1.13, 1.88] | 38.26 [27.83, 48.69] | -8.78 [-9.84, -7.73] | — | — | descriptive |
| 20 | From day five | 3/3 | 0 | 0 | -4.39 | 0.00 | -11.11 | 0.00 | 66.67 | insufficient_sample |
| 60 | New FTDs | 5/7 | 2 | 0 | -1.30 | 0.00 | -12.44 | 100.00 | 100.00 | insufficient_sample |
| 60 | Paired FTDs | 3/5 | 2 | 0 | -1.45 | 0.00 | -12.44 | 100.00 | 100.00 | insufficient_sample |
| 60 | Matched rallies | 3/5 | 2 | 0 | 0.74 | 33.33 | -12.44 | 0.00 | — | insufficient_sample |
| 60 | All eligible closes | 190/250 | 60 | 0 | 0.05 | 10.53 | -12.44 | — | — | insufficient_sample |
| 60 | From day five | 3/3 | 0 | 0 | -0.71 | 0.00 | -12.44 | 100.00 | 100.00 | insufficient_sample |

## ^IXIC · development · 2022-01-03 to 2024-12-31

254/753 sessions usable. Excluded 499 warmup.

6 new FTDs, 38 eligible rally days, 6 prior matches. Day five — 1 no longer active, 2 other score source, 3 scored.

| Sessions | Sample | Used/total | Censored | Missing | Return | Positive | Drawdown | Breach | Warning | Support |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 | New FTDs | 6/6 | 0 | 0 | 1.74 | 100.00 | -1.97 | 16.67 | 50.00 | insufficient_sample |
| 5 | Paired FTDs | 6/6 | 0 | 0 | 1.74 | 100.00 | -1.97 | 16.67 | 50.00 | insufficient_sample |
| 5 | Matched rallies | 6/6 | 0 | 0 | 2.42 | 100.00 | 0.00 | 0.00 | — | insufficient_sample |
| 5 | All eligible closes | 249/254 | 5 | 0 | 0.15 [-0.98, 1.27] | 76.31 [66.59, 86.02] | -2.39 [-3.32, -1.47] | — | — | descriptive |
| 5 | From day five | 3/3 | 0 | 0 | 1.60 | 100.00 | -0.56 | 0.00 | 0.00 | insufficient_sample |
| 20 | New FTDs | 6/6 | 0 | 0 | 6.80 | 100.00 | -2.86 | 16.67 | 50.00 | insufficient_sample |
| 20 | Paired FTDs | 6/6 | 0 | 0 | 6.80 | 100.00 | -2.86 | 16.67 | 50.00 | insufficient_sample |
| 20 | Matched rallies | 6/6 | 0 | 0 | 3.57 | 50.00 | -6.22 | 0.00 | — | insufficient_sample |
| 20 | All eligible closes | 234/254 | 20 | 0 | 0.37 [-1.12, 1.87] | 38.46 [27.95, 48.97] | -8.65 [-9.74, -7.55] | — | — | descriptive |
| 20 | From day five | 3/3 | 0 | 0 | -4.39 | 0.00 | -11.11 | 0.00 | 66.67 | insufficient_sample |
| 60 | New FTDs | 4/6 | 2 | 0 | -1.09 | 0.00 | -12.44 | 50.00 | 100.00 | insufficient_sample |
| 60 | Paired FTDs | 4/6 | 2 | 0 | -1.09 | 0.00 | -12.44 | 50.00 | 100.00 | insufficient_sample |
| 60 | Matched rallies | 4/6 | 2 | 0 | 0.00 | 0.00 | -12.44 | 25.00 | — | insufficient_sample |
| 60 | All eligible closes | 194/254 | 60 | 0 | 0.11 | 11.34 | -12.44 | — | — | insufficient_sample |
| 60 | From day five | 2/3 | 1 | 0 | -1.06 | 0.00 | -12.44 | 50.00 | 100.00 | insufficient_sample |

## ^IXIC · holdout · 2025-01-02 to 2025-12-31

250/250 sessions usable. Excluded none.

7 new FTDs, 51 eligible rally days, 6 prior matches. Day five — 3 no longer active, 1 right censored, 3 scored.

| Sessions | Sample | Used/total | Censored | Missing | Return | Positive | Drawdown | Breach | Warning | Support |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 | New FTDs | 6/7 | 1 | 0 | 1.74 | 100.00 | -2.44 | 50.00 | 66.67 | insufficient_sample |
| 5 | Paired FTDs | 5/6 | 1 | 0 | 1.91 | 100.00 | -2.03 | 40.00 | 60.00 | insufficient_sample |
| 5 | Matched rallies | 5/6 | 1 | 0 | 2.38 | 100.00 | 0.00 | 0.00 | — | insufficient_sample |
| 5 | All eligible closes | 245/250 | 5 | 0 | 0.19 [-0.95, 1.33] | 76.73 [66.91, 86.56] | -2.43 [-3.37, -1.50] | — | — | descriptive |
| 5 | From day five | 3/3 | 0 | 0 | 1.60 | 100.00 | -0.56 | 0.00 | 0.00 | insufficient_sample |
| 20 | New FTDs | 6/7 | 1 | 0 | 6.80 | 100.00 | -3.19 | 50.00 | 66.67 | insufficient_sample |
| 20 | Paired FTDs | 5/6 | 1 | 0 | 7.56 | 100.00 | -2.93 | 40.00 | 60.00 | insufficient_sample |
| 20 | Matched rallies | 5/6 | 1 | 0 | 4.93 | 60.00 | -4.98 | 0.00 | — | insufficient_sample |
| 20 | All eligible closes | 230/250 | 20 | 0 | 0.38 [-1.12, 1.88] | 38.26 [27.83, 48.69] | -8.69 [-9.76, -7.61] | — | — | descriptive |
| 20 | From day five | 3/3 | 0 | 0 | -4.39 | 0.00 | -11.11 | 0.00 | 66.67 | insufficient_sample |
| 60 | New FTDs | 5/7 | 2 | 0 | -1.31 | 0.00 | -12.44 | 100.00 | 100.00 | insufficient_sample |
| 60 | Paired FTDs | 4/6 | 2 | 0 | -1.63 | 0.00 | -12.44 | 100.00 | 100.00 | insufficient_sample |
| 60 | Matched rallies | 4/6 | 2 | 0 | 0.55 | 25.00 | -12.44 | 25.00 | — | insufficient_sample |
| 60 | All eligible closes | 190/250 | 60 | 0 | 0.11 | 12.11 | -12.44 | — | — | insufficient_sample |
| 60 | From day five | 2/3 | 1 | 0 | 0.00 | 0.00 | -12.44 | 100.00 | 100.00 | insufficient_sample |
