---
name: cross-sectional-edge-miner
description: Compare historical US equity signals with simple momentum on identical month-end universes. Use for individual-stock edge discovery, Rank IC, quintile returns, residual momentum, up-day consistency or resilience on falling market days. Requires an offline research_panel v1.0 snapshot and its pinned structural check. Research only.
---

# Cross-Sectional Edge Miner

Measure whether a ranking predicted later stock returns. Use relative-strength-ranker for a current watchlist and quant-method-selector for research design.

## Prerequisites

Use Python 3.11+ with NumPy and an IANA timezone database. No API key or network is needed.
Read [methodology and inputs](references/methodology.md) before running. Obtain a trusted
data-quality-checker research_panel 1.0 report from checker 1.2.0 and independently recorded check hash.
The earlier equity-panel/v1 JSON example is incompatible. If the checker or dated
data is unavailable, identify the missing input and stop.

The miner requires availability from 16:00 ET through the same day's end.
This is stricter than the checker, which allows next-morning data. Supply
complete member bars and enough post-exit prices to measure each holding.
Review WARN messages, especially a long history with no delistings, before
interpreting results. A missing_observations warning blocks analysis.

## Workflow

1. Freeze the universe, benchmark, horizon and cumulative family trial count.
   Use the same snapshot and eligibility rules for all four rankings.
2. From this skill directory run the following command with actual paths and hash.
   Replace 3 with the total trials including earlier variants and horizons.

```bash
python3 scripts/mine_edges.py --manifest panel/manifest.json --report panel/check.json --check-hash "$CHECK_HASH" --horizon 21 --trials 3
```

3. Inspect coverage, skipped names, warnings, independent history and sample length.
   Compare raw and adjusted Rank IC, top quintile versus momentum, year and regime
   stability, concentration, turnover and full round-trip cost sensitivity.
4. Record the check hash, trials and rejected hypotheses in the research ledger.
   Treat the data as seen. Plan an untouched evaluation before portfolio design.

## Output

JSON on stdout contains per-date cohorts and a summary. Invalid input exits 2
with a diagnostic on stderr. INSUFFICIENT_DATA exits 1 and leaves predictive power unknown.
Report results in the user's language. Identify unverified provider history,
overlapping cohorts and unavailable intervals. Never present the diagnostic
long-short spread as an investable return or these observations as a NAV series.
