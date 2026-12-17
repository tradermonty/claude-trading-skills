# Measurement protocol

## Snapshot

Use the data-quality-checker research_panel 1.0 manifest, calendar, historical
membership intervals, security master and observations. Require next_session_open
at 09:30 America/New_York, close observations, explicit availability column,
split_and_dividend_adjusted OHLC, total_return true and delisting_returns included.
Use permanent IDs. Require positive open, close and volume. Add two positive fields
to each observation **before** checking the files.

| Field | Meaning |
|---|---|
| market_close | Same total-return market index level across names each session, e.g. adjusted SPY |
| market_cap | Contemporaneous capitalization in a common currency, never today's value backfilled |

Availability applies to the latest of all fields including those extensions.
Use offset-aware timestamps from 16:00 through the end of the same New York day.
This excludes next-morning releases accepted by the checker and applies even on early closes. Declare benchmark identity,
units and historical vintages in source notes. Ignore pre-membership rows.
Include post-exit prices through the horizon for continues_trading exits.
Only use those prices to label positions opened from a member cohort. Missing required inputs
block the whole comparison. The script loads the snapshot into memory.

Supply a trusted checker 1.2.0 PASS or WARN report without skipped checks or gate flags.
A missing_observations warning blocks analysis. Inspect the reported thresholds
and warning messages, especially no_delistings_over_long_period, for survivorship bias.
Omitting membership_kind selects point_in_time.
Record its check_hash separately at approval and pass that exact value. The loader
compares all five file digests and recomputes the data and threshold hashes.
The hash identifies the inputs and settings. It cannot authenticate the report,
establish true historical membership or certify provider prices or timestamps.

## Signals and availability

Observe 38 consecutive month ends through t from the declared session calendar.
The following month must be present to recognize each end. Use the roster and
industry as of t. Require continuous membership from the first lookback month end
through t. Industry changes across adjacent sessions preserve membership.
A gap restarts the lookback. A delisting date that is not a session moves to the
last session on or before it. Exclude names delisted by t (delisted_by_decision),
names with insufficient listing or membership history (short_history)
and names with effectively zero residual volatility from **all** arms. Require
at least ten eligible names. The decision month's return is omitted.

- Momentum control uses the cumulative return from t−12 to t−1.
- T06 uses (up days minus down days) divided by all sessions over that interval.
  This tests the standalone feature across all eligible names. The notebook's
  positive-momentum prefilter and top-half portfolio are omitted.
- T07 fits 36 monthly returns through t−1 on market returns with an intercept.
  Rank the last 11 residuals' mean divided by their sample standard deviation.
- Resilience uses mean stock minus market daily return on negative market days
  from t−12 to t−1. No down days blocks the comparison.

For each cohort buy at the next session open and mark at the open H sessions
later (default 21). A last trading day during the holding period settles at
that day's close times one plus the numeric terminal return. Hold proceeds in
zero-yield cash. The return must be incremental to the last adjusted close.
An exit on the last trading day's open precedes settlement. A missing fill for a selected name blocks the full comparison to avoid selection on outcomes.

## Reading the report

All returns are decimals. Rank IC is Spearman correlation. Adjusted IC correlates
both midrank vectors after separate least-squares projections on industry dummies,
log capitalization at t, estimated market beta and daily sample volatility.
Incremental Rank IC adds momentum midranks to these controls for each challenger.
Undefined ranks or fewer than three residual degrees of freedom give null
adjusted IC. The portfolios themselves are unadjusted. Q1 is lowest. A tie
shares its rank mass equally, including across quintile boundaries.
Q5 minus Q1 is diagnostic. Q5 minus momentum Q5 compares two long-only baskets.
The year is the decision year. The regime uses the sign of the trailing
12-month market return through t. Subgroups summarize the long-only difference.

Target turnover is half the absolute weight change summed over the union of
successive Q5 targets, before drift. Net top returns charge each cohort a
full entry and exit at 0, 5 or 20 bp per side using (1+r)(1−c)/(1+c)−1.
This stress assumes no netting between cohorts. Concentration includes largest
weight, inverse squared-weight sum and largest absolute weighted return.
Overlapping cohorts are separate experiments with no compounded portfolio.

The mean's approximate standard error uses Bartlett weights max(0,1−gap/H)
on centered products by actual entry-session distance, dividing the double
sum by n(n−1) before taking its square root. This targets mechanical overlap
only. Longer dependence can understate uncertainty. Intervals use a normal
95% approximation with Bonferroni correction across the supplied number of
trials per metric (minimum three new features). Include prior searches and
extra horizons. Exploratory subgroups and multiple metrics require separate
trial accounting. Under ten valid dates, less than two horizons of span or
nonpositive variance gives no interval. Never infer significance from null.
