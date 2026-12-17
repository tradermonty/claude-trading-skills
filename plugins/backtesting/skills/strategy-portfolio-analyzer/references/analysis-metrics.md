# Metrics, redundancy, risk and stress

Conventions follow the auditor's `daily-series-schema.md`. The Sharpe ratio uses a zero risk-free rate and says so; `excess_vs_cash` gives the annualized difference against the cash sleeve separately.

## Scenario metrics

Cumulative net return `NAV_T / NAV_0 - 1`; CAGR only when the window spans at least 365 calendar days (otherwise null with `period_under_one_year`); annualized return; annualized volatility `sample_sd * sqrt(P)`; Sharpe `mean / sd * sqrt(P)`, null when the volatility is numerical noise; positive max drawdown with peak, trough and recovery dates, the running peak including `NAV_0`; sessions underwater and the longest underwater spell in sessions and calendar days; up to five drawdown episodes with depth and recovery date or `unrecovered`; `unrecovered_at_end` with the drawdown and the peak date; incremental costs in currency, as a fraction of capital, and turnover; worst day and worst calendar month (compounded); realized weights (mean, min, max per sleeve).

## Signed differences

Each scenario is compared with the base, with its parent when that differs, with its cash alternative and with its passive alternative. Each difference is `{metric, from, to, change, unit, label, tie}` where `change = to - from`. Units: `percentage_points` for return, volatility and drawdown metrics, `ratio` for Sharpe, `currency` for costs. Example label: `max drawdown 20.0% -> 15.0%: change -5.0 percentage points (lower drawdown)`. A change within `tie_abs` has `tie: true`.

## Redundancy from returns

- Pearson correlation for every pair, with the sample size. It is null with `undefined_reason` `zero_volatility` when either side has no variance.
- Rolling correlation over `rolling_window` sessions: min, median, max, last, window count and undefined count. Fewer sessions than the window give `insufficient_sample`. The full series is in `rolling_correlation.csv`.
- Simultaneous losses: both-negative days, `P(b<0 | a<0)` with counts, and how many of `a`'s worst 5% of days (count stated) `b` also lost. Joint drawdown days (both below their running peak) and the overlap in days of the two maximum-drawdown intervals.
- Clones: `identical` when the largest absolute return difference is at most `identical_abs`; `near_identical` when the correlation is at least `near_identical_corr` and the annualized tracking error at most `near_identical_te`; `scaled_clone_suspect` when only the correlation condition holds. A funded candidate that duplicates a parent sleeve has `diversification: none: candidate duplicates <id>`; the summary gives it no diversification credit.

## Redundancy from holdings (separate section)

Per strategy, the latest snapshot with `as_of` on or before the anchor is used. Later snapshots are listed as `excluded_after_decision_time`. A snapshot older than `max_snapshot_age_days` is `stale` but still used. Coverage is the sum of listed weights including `CASH`; below `coverage_min` it is `partial`. Overlap of two strategies is the sum over common non-cash instruments of `min(w_a, w_b)`: 60/40 against 20/80 in the same two instruments gives 0.60. A missing snapshot, a short or leverage makes the overlap `unknown` for every pair that involves that strategy; it is never 0. Per scenario, aggregate look-through weights give top-1, top-5 and top-10 name weights, the HHI and sector totals, labeled `lower_bound` when a sleeve with weight lacks holdings. Instrument IDs are shown only as `inst-<8 hex of sha256>`.

## Risk contributions

One sample covariance (n - 1) over the aligned sleeve returns serves every scenario. The row and column of a zero-volatility sleeve are zero. For reference weights `w` (the `target` weights and the mean realized weights, both stated): `variance = w' S w`, `RC_i = w_i (S w)_i`, `RC%_i = RC_i / variance`. `RC%` is null with `undefined_reason: zero_portfolio_volatility` when the variance is not positive or the volatility is numerical noise. A contribution below -1e-12 is labeled a hedge. `capital_balanced_risk_concentrated` is set when `RC% - weight` reaches `risk_capital_gap` for a sleeve, or when a sleeve carries more than half of the risk while holding at most half of the capital. For drifting policies the contributions at reference weights approximate the realized path.

## Stress behavior

For each comparison and each declared window: sessions inside, cumulative return of each side, the difference and its share of the total excess. Outside the windows: sessions and the annualized difference. The split is `unverified`, with a reason, when any window or the normal period has fewer than 5 sessions; zero observations is the extreme case. Otherwise `crisis_benefit` holds the per-window differences and `normal_period_drag` the annualized outside difference. `single_episode_concentration` is flagged when the largest window share exceeds `single_window_share_max`, and is undefined when the total excess is not positive.

## Risk limits

`max_drawdown`, `max_volatility`, `max_single_weight` (largest non-cash target weight) and `max_risk_share` (largest target risk share). A breach is `value > limit + 1e-12`; equality up to round-off is not a breach. Each row shows the limit, the value, the excess in percentage points and whether the limit was predeclared.
