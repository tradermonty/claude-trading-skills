# AI judgment replay

**simulation** · rebound · 30 symbols · 5 slots · 50,000.00 USD per policy

Every 300 s, wait 2000 ms for review, then allow 250 ms for execution. Use the next ask and the first bid after holding 60 s. Apply 2 bp slippage and 1 bp fees per side.

## Paired results after costs (USD)

Each difference subtracts the second policy from the first. Only complete pairs count.
The 95% range resamples session groups. Small samples cannot establish an edge.

| Comparison | Days | Groups | Net difference | Per day | Eligible | Per eligible | Win/tie/loss | 95% range per day | Coverage or outcome |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| ai_vs_features | 4/5 | 4 | 36.82 | 9.21 | 35 | 1.05 | 2/1/1 | -369.65 to 394.30 | incomplete_coverage |
| ai_vs_rules | 4/5 | 4 | 1,026.53 | 256.63 | 35 | 29.33 | 3/1/0 | 2.97 to 510.29 | incomplete_coverage |
| features_vs_rules | 5/5 | 5 | 989.70 | 197.94 | 36 | 27.49 | 1/4/0 | 0.00 to 593.82 | higher_in_sample |
| selection_only_vs_features | 4/5 | 4 | -488.91 | -122.23 | 35 | -13.97 | 1/2/1 | -371.14 to 4.46 | incomplete_coverage |
| timing_only_vs_fixed_features | 4/5 | 4 | 531.67 | 132.92 | 35 | 15.19 | 2/2/0 | 0.00 to 394.30 | incomplete_coverage |
| ai_vs_selection_only | 4/5 | 4 | 525.73 | 131.43 | 35 | 15.02 | 1/3/0 | 0.00 to 394.30 | incomplete_coverage |

## Portfolio paths and selection diagnostics

Drawdown and exposure cover each observed cash path, including skipped decisions.
Fill rate counts completed round trips per selection. Abstentions use all eligible rows.
Selected means include known unfilled attempts at zero. Excursions use completed trades only.

| Policy | Eligible | Missing | Selected | Filled | Fill % | Abstain % | Drawdown % | Exposure % | Mean selected USD | Mean filled USD | MAE % | MFE % | Median / p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| rules | 36 | 0 | 9 | 9 | 100.00 | 0.00 | 0.58 | 0.09 | -27.93 | -27.93 | -1.81 | 1.31 | n/a / n/a |
| features | 36 | 0 | 9 | 9 | 100.00 | 0.00 | 0.31 | 0.09 | 82.03 | 82.03 | -0.73 | 1.31 | n/a / n/a |
| selection_only | 36 | 1 | 7 | 7 | 100.00 | 2.78 | 0.31 | 0.07 | 36.48 | 36.48 | -0.85 | 0.97 | 1,000.00 / 1,000.00 |
| fixed_features | 36 | 0 | 9 | 9 | 100.00 | 0.00 | 0.31 | 0.09 | 82.03 | 82.03 | -0.73 | 1.31 | n/a / n/a |
| timing_only | 36 | 1 | 7 | 6 | 85.71 | 2.78 | 0.31 | 0.06 | 182.27 | 212.65 | -0.31 | 2.17 | 1,000.00 / 1,000.00 |
| ai | 36 | 1 | 7 | 6 | 85.71 | 2.78 | 0.31 | 0.06 | 111.58 | 130.18 | -0.31 | 1.34 | 1,000.00 / 1,000.00 |

## AI compared with features

| Day | First policy | Second policy | Added | Displaced | First net | Second net | Difference |
|---|---|---|---|---|---:|---:|---:|
| 2025-01-06 | SIM002, SIM007, SIM011, SIM019, SIM027 | SIM002, SIM007, SIM011, SIM019, SIM005 | SIM027 | SIM005 | 267.21 | 762.06 | -494.85 |
| 2025-01-07 | SIM002, SIM007 | SIM002, SIM007 | - | - | 513.85 | -11.88 | 525.73 |
| 2025-01-08 | - | - | - | - | 0.00 | 0.00 | 0.00 |
| 2025-01-09 | - | SIM002 | - | SIM002 | n/a | n/a | n/a |
| 2025-01-10 | - | SIM002 | - | SIM002 | 0.00 | -5.94 | 5.94 |

Realized outcomes for names omitted by AI, measured in the comparison portfolio

- 2025-01-06 SIM005 — 587.88 USD (missed winner)
- 2025-01-10 SIM002 — -5.94 USD (avoided loss)

## AI compared with rules

| Day | First policy | Second policy | Added | Displaced | First net | Second net | Difference |
|---|---|---|---|---|---:|---:|---:|
| 2025-01-06 | SIM002, SIM007, SIM011, SIM019, SIM027 | SIM001, SIM002, SIM003, SIM004, SIM005 | SIM007, SIM011, SIM019, SIM027 | SIM001, SIM003, SIM004, SIM005 | 267.21 | -227.64 | 494.85 |
| 2025-01-07 | SIM002, SIM007 | SIM002, SIM007 | - | - | 513.85 | -11.88 | 525.73 |
| 2025-01-08 | - | - | - | - | 0.00 | 0.00 | 0.00 |
| 2025-01-09 | - | SIM002 | - | SIM002 | n/a | n/a | n/a |
| 2025-01-10 | - | SIM002 | - | SIM002 | 0.00 | -5.94 | 5.94 |

Realized outcomes for names omitted by AI, measured in the comparison portfolio

- 2025-01-06 SIM001 — -995.64 USD (avoided loss)
- 2025-01-06 SIM003 — -5.94 USD (avoided loss)
- 2025-01-06 SIM004 — -5.94 USD (avoided loss)
- 2025-01-06 SIM005 — 587.88 USD (missed winner)
- 2025-01-10 SIM002 — -5.94 USD (avoided loss)

## Same shortlist, different decision times

- 2025-01-07 SIM002 had 2025-01-07T14:35:03Z (-401.82 USD) under fixed selection. The timing filter produced 2025-01-07T14:40:03Z (513.85 USD).
- 2025-01-07 SIM007 had 2025-01-07T14:35:03Z (389.94 USD) under fixed selection. The timing filter produced entry_cap (0.00 USD).

## Exclusions and execution limits

- rules — episode_already_attempted (2), excluded (144), outside_slots (25)
- features — episode_already_attempted (2), excluded (144), outside_slots (25)
- selection_only — abstained (1), episode_already_attempted (2), excluded (144), outside_slots (25), timeout (1)
- fixed_features — episode_already_attempted (2), excluded (144), outside_fixed_cohort (25)
- timing_only — abstained (1), excluded (144), outside_fixed_cohort (25), timeout (1), wait (2), entry_cap (1)
- ai — abstained (1), excluded (144), outside_slots (25), timeout (1), wait (2), entry_cap (1)

Matched monitor changes under audit only — 0.
Tables show up to 30 sessions or timing changes and 12 symbols per cell.
Missing pairs are omitted from differences. An observed no-trade counts as zero.
See results.json for all attempts and exclusions when saving a bundle.

Frozen plan `sha256:f7468fa33ed5b447d6e3cac4636a4502f817434fdd9e2f9cf092ac86e96fd9cb`

Experiment `sha256:352a3efda202bcfd9b1f0ac698b71e638e20c05e5f83e8f835deae1828460658`
