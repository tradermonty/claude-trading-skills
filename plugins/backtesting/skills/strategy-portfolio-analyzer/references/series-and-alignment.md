# Series validation and alignment

The series code is copied from `trading-strategy-auditor` (`auditor_io.py` and `auditor_series.py` at commit 10f69461) so that this skill package is self-contained. `scripts/tests/test_auditor_parity.py` compares the copies with the real auditor modules and fails on drift.

## Series files

A series CSV has a `date` column and exactly one of `nav` or `net_return`. A `gross_return` column is rejected. `nav` must be above zero and `net_return` above -1. Values are plain decimals: `1_000`, `nan` and `inf` are rejected. At most 200,000 rows.

A `net_return` series needs `initial_capital` and a `start_date` before its first row. The `start_date` is its anchor and must be the session just before the first return.

## Probes (all must pass, otherwise exit 2)

`columns`, `date_format`, `order`, `duplicates`, `finite`, `gaps`, `off_calendar`, `coverage`, `initial_capital`, `flows` and `basis`. The failing probe is part of the error code: `series_invalid:<strategy>:<probe>`.

- A gap is a calendar session with no row and no entry in `calendar.explained_gaps`.
- Nothing is zero-filled or forward-filled. A cash series with missing dates is missing data, never zero yield.
- `coverage`: an anchor row on or before `window.start`, and the last kept return on the last session on or before `window.end`.
- A `nav` series must have `flow_treatment: none`. A `net_return` series must be flow adjusted.

## Calendar

`weekdays` minus `holidays`, `all_days`, or a `sessions_artifact` CSV with a `date` column that is bound by SHA-256. Periods per year are 365 for `all_days` and 252 otherwise. A sessions calendar must reach both ends of the window.

## Alignment

- **strict** (default): the anchor and the kept return dates of every strategy must be identical. Otherwise `window_mismatch` lists, per strategy, the first 20 differing dates. A series that does not cover the window fails its own `coverage` probe and, when other series pass, also raises `window_mismatch`.
- **common_window**: requires `requested_by_user: true` and a reason. The effective window runs from the latest anchor to the earliest last date. Inside it the date sets must still be identical, because dropping an interior date would lose a return. Every strategy must have a row on the common anchor (`anchor_missing`), and the anchor must be a calendar session (`anchor_not_session`). The report lists the exclusions of every strategy with count, first date, last date and the reason `outside common window`. The effective window applies to every scenario, metric and file.
- At least two aligned return dates are required (`window_too_short`).

Rows dated after the end of the window are never used.
