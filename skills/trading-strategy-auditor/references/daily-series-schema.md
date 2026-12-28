# Daily Series CSV, Alignment and Formulas

## Columns

UTF-8 (BOM tolerated), comma-separated, one header row, no duplicate names, at most 200,000 rows.

| Column | Rule |
|---|---|
| `date` | `YYYY-MM-DD`, checked by regex before parsing |
| `nav` | exactly one of `nav` / `net_return`; positive finite decimal |
| `net_return` | exactly one of `nav` / `net_return`; finite decimal greater than -1 (0.01 = 1%) |
| `turnover`, `net_exposure` | optional, diagnostic only |

Both `nav` and `net_return`, or a `gross_return` column, is rejected: the auditor never mixes gross and net and never subtracts costs itself. Other columns are ignored and listed by name only. Numbers must match a strict decimal pattern; `nan`, `inf`, `1_000`, ` 1 ` and values past the float range are rejected.

## Validation probes

`columns`, `date_format`, `order`, `duplicates`, `finite`, `gaps`, `off_calendar`, `coverage`, `initial_capital`, `flows`, `basis`. Gaps are never zero-filled or forward-filled. A gap is a session between the first and last row that is absent and not listed in `calendar.explained_gaps`. For a `net_return` series the check starts after `start_date`, so `start_date` must be the session immediately before the first row; a `start_date` far earlier leaves unexplained sessions and fails `gaps`. A span over 80 years cannot be checked and fails `gaps` with that reason. A `net_return` series without a valid `initial_capital` and `start_date` fails `initial_capital` and is not used downstream. A NAV series with a `flow_treatment` other than `none` fails `flows`: supply a flow-adjusted `net_return` series instead.

## Return dates, truncation and alignment

- NAV series: row k > 0 yields a return dated `date_k`, `r_k = NAV_k / NAV_{k-1} - 1`. Row 0 is the anchor and has no return.
- `net_return` series: each row is a return on that date. `NAV_0 = initial_capital` at `start_date`.
- Truncation: the anchor is the last row on or before `claim.period.start`. Returns kept are those dated after the anchor and on or before `claim.period.end`.
- Coverage: an anchor exists and the last kept return is the last calendar session on or before `claim.period.end`. A `sessions_artifact` calendar must itself cover the claim: its first session is on or before `claim.period.start`, its last session is no more than 7 calendar days before `claim.period.end` (so a claim that ends on a weekend passes with a calendar through the last Friday), and a declared artifact `scope.period` ends on or after `claim.period.end`. A calendar that stops earlier fails coverage. The PASS records `calendar_end_slack_days: 7`.
- Values that overflow (NAV or return not finite, or a metric that overflows) fail the `finite` probe or leave that metric null; no output ever holds `inf` or `NaN`.
- Two series align only if their kept return-date sets are identical. Differences are listed (first 20) and fail the pair's `alignment` probe. Nothing is reindexed or filled.

## Formulas

- Cumulative return: `NAV_T / NAV_0 - 1`.
- CAGR: `(NAV_T / NAV_0) ** (365.25 / D) - 1`, D in calendar days from the anchor to the last return. Under 365 days the CAGR is `NOT_TESTED` (`period_under_one_year`) and a reported CAGR is not compared at all: the record says `period under one year; CAGR not compared`, with no blocker. The cumulative return is compared only when it is reported as `total_return`.
- Annualized return: `prod(1 + r) ** (P / n) - 1`, P = 252 for `weekdays` and session calendars, 365 for `all_days`.
- Sharpe: `mean(r) / stdev(r) * sqrt(P)` with the sample standard deviation. When the standard deviation is at most 1e-15, or at most 1e-12 times the absolute mean, the returns are treated as equal and the Sharpe is null (undefined).
- Maximum drawdown: `max_t (1 - NAV_t / max_{s<=t} NAV_s)`, running peak includes `NAV_0`. Peak, trough and recovery dates are reported.
- Sharpe: `mean(r) / stdev(r) * sqrt(P)`, sample stdev, risk-free rate zero, null if the stdev is 0.

Hand check: NAV 100, 120, 90, 108 has running peaks 100, 120, 120, 120, drawdowns 0, 0, 0.25, 0.10, so the maximum drawdown is 25% and the cumulative return is +8%.

## Tolerance and materiality

| Unit | Metrics | Tolerance | Materiality |
|---|---|---|---|
| percent | cagr, total_return, annualized_return, max_drawdown | `max(0.0005, 0.5 * 10 ** -(decimals + 2))` | 1 percentage point |
| ratio | sharpe | `max(0.005, 0.5 * 10 ** -decimals)` | 0.10 |
| count | trade_count | exact | 2% of the reported count, at least 1 trade |
| currency | total_costs | 0.5% relative | 5% relative |

The effective tolerance is capped at the materiality threshold, so a declared tolerance above materiality cannot let a material deviation pass; the A1 criterion states the cap. A comparison adds 1e-12 for float noise. A material, run-bound, convention-matched deviation is INVALID_BACKTEST (`reproduction_contradiction`). Any other mismatch is INSUFFICIENT_EVIDENCE (`reproduction_unresolved`). A missing or different convention is `NOT_TESTED`, never FAIL.

## Fills CSV

Header `date,symbol,side,quantity,price,fees,decision_date`. `side` is `buy`, `sell`, `short` or `cover`. Round trips are FIFO open/close pairs per symbol and direction, counted when an opening fill is fully closed. Fills are sorted by date (openings before closings on the same day, then every field) before pairing, so file order does not matter. Symbols are never echoed; only the distinct count is.

## Episodes and distributions CSV

For episodes, supply `auditor_episodes.csv` from `rebound-episode-analyzer` or a standalone CSV with the exact header `entry_date,exit_date` and ISO dates. Register it as an `episodes_csv` artifact and reference its ID in `episodes`. For the rebound export, the dates denote first fill and recovery. The other episode report contains different columns and cannot serve as this input.

A7 ranks complete intervals within the claim through `as_of`. It excludes the return dated on the entry close and includes the return dated on the exit close. Both closes must be observed, with the anchor allowed as the entry. Intervals may touch at one close. Same-day entries and exits contain no daily return, so the auditor counts them separately and skips them. Duplicate or overlapping return intervals prevent ranking. Disjoint intervals keep returns from being counted twice but cannot guarantee statistical independence. See the [example](manifest-schema.md#optional-a7-sensitivity).

Distributions use the header `date,amount_per_unit`.
