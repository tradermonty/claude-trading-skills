# Earnings event protocol

## Data contract

The manifest, dated security master, membership, observations and calendar
follow the data-quality-checker research_panel 1.0 contract. Use historical
membership, New York close observations, next_session_open at 09:30, numeric
delisting returns and split_and_dividend_adjusted total-return OHLC. Include
offset-aware availability timestamps and add close_at to calendar.csv before
checking. For example, 2026-01-08T16:00:00-05:00 is a fictional regular
close. Use actual shortened sessions and offsets. Pin the trusted report's
check_hash. Require PASS or WARN without gate flags or skipped checks.
The loader compares the five file digests and recomputes the threshold hash.
A hash cannot authenticate a report or certify historical provider coverage.

Use the JSON structure in assets/events.json. Declare source and vintage,
initial_prints_only, eps_on_price_basis and complete_calendar for the entire
feed. Include every release in the panel period, even if consensus is missing.
An empty consensus list retains an announcement in the reporting-day count.
The event file has a separate SHA-256 in the output. Archive both inputs.
Completeness and adjustment declarations are researcher attestations.

- Use one original announcement per permanent security_id and fiscal period.
  Omit revision or set it to zero. Duplicate releases and revised actuals block
  analysis. Use ISO timestamps with explicit offsets. released_at is publication
  and available_at is when all supplied first-print fields were usable.
- Supply eps and optional revenue on the original accounting basis. Each
  consensus row is a full vintage of median forecasts for the same quarter,
  with publication as_of and separate ingestion available_at. Select the latest
  publication with both clocks strictly before release. Never backfill gaps
  with a later revision. Use consistent revenue units and scale both EPS values
  to the share and currency basis of the pre-release adjusted price.
- Supply history for at least 252 complete prior reaction sessions plus a
  preceding close for percentile splits. Include 62 sessions after the final
  event to observe all delayed horizons. Shorter snapshots return partial data.

## Clock and selection

Map a release to the first declared close strictly after publication. Releases
at close roll to the next session. Intraday announcements count toward reporting
density but are excluded from return cohorts to avoid pre-announcement intraday
moves. Require actuals and both closes available strictly before the following
open. An incomplete feed or unavailable releases can bias busy-day comparisons.
No late event is rescued by delaying the fill.

Each classified event carries release_timing based on released_at in New York.
The exchange calendar determines the session and its actual close, including
short sessions. A release before the session open is before_open. A release
at or after that session’s close is after_close. A release on a date without
a session is non_session. A release exactly at the open is intraday.
Availability affects eligibility only. For example, Friday evening and Monday
premarket can share Monday’s reaction close and still belong to separate groups.

Compare summary groups before_open and after_close at the same delay, horizon
and cost. Use beat/muted/before_open and beat/muted/after_close to hold surprise
direction and reaction type fixed. Groups appear only for observed events.
Check n_dates, n_events and exclusions. These descriptive splits share controls
and dates. Their individual intervals do not test the difference between groups.

Surprise equals first EPS minus prior consensus EPS divided by the previous
close. The initial return compares reaction close to previous close. Absolute
moves below 1% are muted. Other nonzero surprises are aligned or contrary by
sign. Exact forecast matches are inline. The 1% cutoff is a design assumption.

- E01 requires positive surprise at or above the nearest-rank 90th percentile
  of measurable surprises from the previous 252 sessions. No current peers
  enter that threshold. A sparse history can make the threshold unstable.
- E02 also requires a revenue beat. Missing revenue gives null.
- E03 also requires other timely reporting issuers to reach the 80th percentile
  of prior daily issuer counts, with a minimum of one. Include zero days.
  Ties can increase the busy share. Missing history gives null, never ordinary.

These are feature studies adapted from the ideator recipes. Match all other
same-industry members on the reaction session except that session's known
reporters. Equal weight is frozen at entry. No size or surprise matching is
claimed. E01/revenue_known and E01/ordinary are descriptive comparison groups.
They do not isolate a causal effect of attention or revenue.

## Returns and uncertainty

Use next open and one additional session of delay. Measure open-to-open
returns over 1, 5, 20 and 60 sessions. A zero-volume or missing required fill
on either side invalidates that window. Never drop a failed peer and reweight.
Settle delistings before exit at final close times one plus incremental terminal
return, then zero-yield cash. A last-day open exit precedes settlement.
A delisting date that is not a session settles at the last session on or before it.
Subtract peer gross return from stock return after charging 0, 5 or 20 bp
per side via (1+r)(1−c)/(1+c)−1. This deliberately leaves peers cost-free.
Returns are decimals. These are independent hypothetical cohorts, not NAV.

Preserve all windows in events. Within each security, delay and horizon,
retain the first eligible signal and suppress subsequent overlapping signals
in summaries even if the first outcome later proves unavailable. Adjacent
windows may share the exit/entry open. Track excluded counts per cell.
Average usable observations by reaction date, then weight dates equally.
For centered date means u and n dates, estimate variance of the mean by
summing u_i u_j times max(0,1−session_distance/H) over all ordered pairs
and dividing by n(n−1). Approximate 95% normal intervals are null below ten
dates, less than two horizons of span, or nonpositive variance. This addresses
mechanical overlap only. Repeated issuers, shared controls, sparse events,
missing outcomes and multiple comparisons limit inference. Log all variants
and reserve unseen data before evaluating a tradable strategy.
