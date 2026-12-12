# Methodology

## Universe and date alignment

Start with an explicitly saved membership list, including download failures. Use the benchmark's complete, dated daily EOD history as the common session grid. Evaluate at a completed session present in that history. A 63-session return compares the evaluation close with the close 63 intervals earlier and requires 64 observations. The standard method needs 253 prices for 252 intervals.

Require valid positive finite adjusted closes at every required date. Do not use each stock's own last 253 bars without aligning dates: suspensions, stale quotes and missing sessions can otherwise create different windows. Exclude short histories instead of reweighting IPOs into the full-history population. Ignore future bars and disclose their count. The engine cannot detect every missing benchmark session by itself: acquire a complete daily benchmark calendar first.

The standalone fetcher resolves a requested calendar date to the latest completed benchmark session, retains the requested date in provenance, and excludes today's bar before a conservative US Eastern 17:00 cutoff. This is an EOD workflow. The engine expects that normalized effective session date and does not silently move it backward.

## Return and excess calculations

For symbol i and lookback h:

`return_pct(i,h) = 100 * (close(i,t) / close(i,t-h) - 1)`

`excess_pp(i,h) = return_pct(i,h) - return_pct(benchmark,h)`

Default score:

`weighted_return_pct = 0.40*R63 + 0.20*R126 + 0.20*R189 + 0.20*R252`

`weighted_excess_pp = 0.40*E63 + 0.20*E126 + 0.20*E189 + 0.20*E252`

Horizons overlap; this emphasizes recent movement and is not an average of disjoint quarters. Single-period `3m`, `6m`, `12m` methods use 63, 126, 252 return intervals. These are trading-period approximations, not exact calendar-month anniversaries.

Subtracting the same weighted benchmark return from every stock cannot change their order. Switching SPY to QQQ changes excess figures and positive-excess filtering; with identical dates/weights/eligibility it does not change cross-sectional ranks. A different benchmark calendar can change eligibility, which is a separate effect.

Use percentage **points** for arithmetic return differences: +20% stock return minus +10% benchmark return is +10 percentage points. Do not call this difference the return on a price-ratio trade. No beta regression or risk adjustment is performed.

Default basis is split-adjusted price performance excluding dividends. `total_return` uses the provider's consistent split-and-dividend-adjusted return proxy for every stock and benchmark. Preserve provider methodology and do not mix bases.

## Rank and percentile

Sort valid stocks by weighted price return, highest first. Ties receive competition ranks (1, 1, 3). Group ties after rounding the score to 10 decimal places.

For N>1, calculate ascending midrank as the average of the ascending positions occupied by a tied group. Then:

`rs_percentile = 100 * (ascending_midrank - 1) / (N - 1)`

The strongest unique stock is 100; the weakest is 0. All equal scores receive 50. For N=1 return null. Disclose small N instead of artificially capping genuine percentiles. These conventions can differ from other providers' percentile formulas.

This statistic describes the actual valid comparison population. It is neither a fixed-threshold RS estimate nor the official IBD 1–99 RS Rating. Percentile filters are inclusive; ties and small N affect counts. A `top` limit may cut a tie, but full records retain their equal percentile in JSON/CSV. Do not claim percentile>=90 always selects exactly 10% of a small or tied universe.

## Diagnostics and filtering

Compute SMA50/200 only with complete benchmark-aligned windows. Use the maximum adjusted close over 252 sessions for the 52-week-high diagnostic, then `pct_below_52w_high = 100*(highest_close-latest_close)/highest_close`. This is a highest-**close** diagnostic, not an intraday high. Use null for unavailable diagnostics.

Rank the full valid population once, then apply optional percentile, weighted-excess, price, SMA200 and high-proximity filters. Retain the original universe rank and percentile. A missing diagnostic cannot pass its filter. Recompute percentiles on a smaller group only when the user explicitly redefines the comparison universe.

## Coverage and interpretation

Disclose incomplete universe enumeration separately from missing prices within the roster. List every exclusion. Label partial reports provisional among available eligible stocks. `--require-complete` provides a stricter automation gate.

A top-ranked stock can still be declining or underperforming the benchmark. Ranking supports candidate discovery, not an entry decision or a profitability forecast. Current membership plus historical prices is not a survivorship-free backtest.

The weights align with the existing VCP calculator's 3/6/9/12-month convention. This skill adds date alignment, an explicit full roster and true population ranking without VCP/trend eligibility gates. Reference: https://github.com/tradermonty/claude-trading-skills/blob/main/skills/vcp-screener/scripts/calculators/relative_strength_calculator.py
