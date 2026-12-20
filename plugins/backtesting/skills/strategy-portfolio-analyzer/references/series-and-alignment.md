# Series validation and alignment

The analyzer derives its series code from `trading-strategy-auditor` (`auditor_io.py` and `auditor_series.py` at commit 10f69461). `scripts/tests/test_auditor_parity.py` checks shared behavior against the auditor modules. It also covers the analyzer's stricter CSV row checks and date arithmetic at the calendar bounds.

## Series files

A series CSV has a `date` column and exactly one of `nav` or `net_return`. A `gross_return` column is rejected. `nav` must be above zero and `net_return` above -1. Values are plain decimals: `1_000`, `nan` and `inf` are rejected. At most 200,000 rows. Every data row must have exactly as many fields as the header. A row with more or fewer is rejected with the file and the line number (`series_invalid:<strategy>:columns`, exit 2); nothing is repaired. In particular an unquoted thousands separator (`1,000.00`) is two fields, not the number 1000; a quoted `"1,000.00"` is one field and then fails as a non-numeric value (`finite`).

A `net_return` series needs `initial_capital` and a `start_date` before its first row. The `start_date` is its anchor and must be the session just before the first return, allowing for explained gaps. The analyzer checks that this original anchor is a calendar session even when alignment later selects a different anchor. A non-session fails with `anchor_not_session` at `strategies[i].start_date`.

## Probes (all must pass, otherwise exit 2)

`columns`, `date_format`, `order`, `duplicates`, `finite`, `gaps`, `off_calendar`, `coverage`, `initial_capital`, `flows` and `basis`. The failing probe is part of the error code: `series_invalid:<strategy>:<probe>`.

- A gap is a calendar session with no row and no entry in `calendar.explained_gaps`. An explained gap must really be missing: a date inside the window that has a row in any series is rejected (`explained_gap_observed`); dates outside the window are not checked, because rows outside it are never evaluated, and the rebalance schedule never skips a date that has a row.
- Nothing is zero-filled or forward-filled. A cash series with missing dates is missing data, never zero yield.
- `coverage`: an anchor row on or before `window.start`, and the last kept return on the last session on or before `window.end`.
- A `nav` series must have `flow_treatment: none`. A `net_return` series must be flow adjusted.

## Calendar

`weekdays` minus `holidays`, `all_days`, or a `sessions_artifact` CSV with a `date` column that is bound by SHA-256. Periods per year are 365 for `all_days` and 252 otherwise. A sessions calendar must reach both ends of the window. On a weekdays calendar, the coverage check looks back through all declared holidays and weekends to find the final session, even if the closure lasts 60 days or more.

For calendar rebalancing, the analyzer finds the next session on the calendar, skipping holidays and explained gaps even across long closures. If that session falls in a new week, month or quarter under the selected policy, the portfolio rebalances at the current close. There is no rebalance after the final return.

## Alignment

- **strict** (default): the anchor and the kept return dates of every strategy must be identical. Otherwise `window_mismatch` lists, per strategy, the first 20 differing dates. A series that does not cover the window fails its own `coverage` probe and, when other series pass, also raises `window_mismatch`.
- **common_window**: requires `requested_by_user: true` and a reason. The effective window runs from the latest anchor to the earliest last date. Inside it the date sets must still be identical, because dropping an interior date would lose a return. Every strategy must have a row on the common anchor (`anchor_missing`), and the anchor must be a calendar session (`anchor_not_session`). The report lists the exclusions of every strategy with count, first date, last date and the reason `outside common window`. The effective window applies to every scenario, metric and file.
- At least two aligned return dates are required (`window_too_short`).

## Evaluation cut-off

Rows dated after the end of the window are never used, and they cannot change any number in the report. They can still make the file fail its structure checks. The whole file is still bound by its SHA-256 and its CSV structure (columns, date format, values, order, duplicates) is checked in full. The period-dependent checks, that is gaps, off-calendar rows and the cumulative NAV, run only on the rows dated on or before `window.end`. The report states what was evaluated: `strategies[].series` has `rows`, `first_date`, `last_date`, `rows_in_file`, `rows_ignored_after_cutoff` and `evaluated_through`, and `alignment.evaluation_cutoff` repeats the cut-off.
