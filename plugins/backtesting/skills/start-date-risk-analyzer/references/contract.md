# Start date risk input and calculation contract

Use the [fictional manifest](../assets/example/manifest.json) as a template and compare the run to the [hand-calculated results](../assets/example/expected.json). Keep local data, account descriptions and reports private. Use neutral scenario IDs because they appear in both reports.

## One experiment per manifest

Use UTF-8 JSON with schema `start_date_risk/1.0`. All keys shown in the example are required for their mode. Duplicate and unknown keys are errors. All dates are ISO calendar dates (`YYYY-MM-DD`). Date arrays must be strictly increasing.

| Field | Meaning |
|---|---|
| `calendar` | Full list of expected closes, including the first anchor. Independently check for omitted sessions. Use a daily calendar for daily observations or month ends for monthly observations. |
| `as_of` | Inclusive cutoff within the span of the calendar. If between closes, use the last close on or before it. |
| `starts` | Scheduled closing dates from the calendar through the cutoff, at most one per month. Each is a new opening balance. |
| `horizons_months` | Increasing list of up to 12 distinct integers from 1 to 120. Use `[3, 6, 12]` for the standard study. |
| `currency`, `capital` | Three uppercase letters and a positive amount shared by every start. Supply all values in that currency. There is no FX conversion. |
| `fixed_fee` | A nonnegative `amount`, an explicit list of calendar `dates` and a boolean `included`. Use zero and an empty list for no fixed fee. |
| `scenarios` | One to ten objects with unique IDs matching `[a-z0-9][a-z0-9-]{0,39}`. Each uses one of the modes below. |

The manifest and each CSV are limited to 16 MiB apiece, with a combined CSV budget of 128 MiB. The calendar and each CSV may contain up to 200,000 observations. The product of the numbers of scenarios, dates and starts may be at most 20 million.

## Modes and evidence

- `existing_history` uses one `series`. Start at the declared capital on each scheduled close, retaining the subsequent returns of the ongoing strategy. Existing positions may contribute to those returns.
- `new_account` uses a `replays` array. Every supplied replay must name its scheduled `start`, matching `opening_capital`, initial `positions`, `funding` constraints, `execution` constraints and its own `series`. Describe the last three assumptions in nonempty text. The series anchor must equal the replay start. If using NAV, its opening value must equal capital. Use a separate file per replay. Verify independent generation upstream. The analyzer can reject reuse of a history path but cannot detect a relabeled copy.
- Leave an unavailable replay out of the array. This produces a visible `missing_replay` record. A declared file that cannot be verified fails the run.

## Series

Supply a relative `path` under the manifest directory, lowercase hex `sha256` of the complete file bytes, `flow_adjusted: true`, an `anchor` close on the calendar through the cutoff and exactly one `value_column`. Use plain file names with letters, digits, dots, underscores and hyphens, with forward slashes between directories. Absolute paths, parent traversal and symlinks are rejected.

Use UTF-8 CSV with a unique header, a `date` column and strictly increasing rows from the anchor onward. Strip deposits and withdrawals upstream. Include all variable costs on a consistent basis. Only the selected numeric column enters the calculation.

| Column | Anchor and subsequent rows |
|---|---|
| `nav` | Require a positive NAV on the anchor. Apply each subsequent close divided by the previous close. A zero NAV depletes the series. A later positive NAV would require a new experiment. |
| `net_return` | Leave the anchor return empty or omit that row. Each later value is the decimal return since the immediately preceding calendar close. For a 2% decline use `-0.02`. A return of `-1` depletes the series. |

Rows after the cutoff are structurally checked and hashed but never priced. A missing observation inside a window breaks that window. A later start can stand on its own if its opening base is valid and the subsequent intervals are complete. No start can rebase a history at or after depletion.

### Import a Strategy Portfolio Analyzer scenario

Copy one `scenarios/<id>_nav.csv` into the local study directory. Retain its first row as the anchor. Set the mode to `existing_history`, select `nav` and set `anchor` to that row's date. Use the digest of the unchanged CSV. Other columns, including `net_return` and incremental costs, are ignored. Check the source calendar, flow adjustment and fee basis before importing. Do not deduct embedded costs again.

## Time, fees and recovery

1. Each window starts at the opening close. The next calendar observation supplies its first return. Add calendar months to find its anniversary. Month-end starts stay at calendar month end. Otherwise clamp the starting day to the last day of a shorter month.
2. Once the anniversary is reached, use the last scheduled close on or before it. Require at least one observation after opening. A window whose anniversary has yet to arrive stays `incomplete` even if the last available close was profitable. A known gap or missing replay takes precedence over incomplete status.
3. Apply each return, then deduct the fixed fee on listed dates strictly after opening, capped at the remaining balance. Zero stays zero. When `included` is true, the input already bears the fee and `fees_deducted` counts zero additional charges. Rebasing preserves embedded percentage effects. To vary capital against the same fixed dollar fee, provide a series before that fee and set `included` to false.
4. Net return equals ending balance divided by opening capital minus one. Maximum drawdown is the largest proportional decline from any running peak including the opening close, expressed as a positive magnitude. These calculations observe closes only.
5. Record the first close strictly below opening capital, then the first later close at or above it. Count calendar days between the two. A completed horizon never borrows a later recovery. The separate cutoff view describes all scheduled starts with continuous observations through the cutoff, including recent starts.

## Reading the report

A successful run writes `report.md` and `report.json` in a new directory. Invalid inputs or output errors exit with code 2. The JSON schema is `start_date_risk_report/1.0`. Returns, drawdowns and frequencies are fractions. Unavailable values are null. The report records the manifest and series hashes so that a run can be checked against the inputs.

- `windows` and `summary` separate `complete`, `incomplete`, `missing_data` and `missing_replay`. Only complete windows enter losses, wins, flat starts, worst and median outcomes. An empty denominator yields a null frequency.
- `through_cutoff` and `cutoff_counts` distinguish never regaining opening capital after the first loss (`unrecovered`) from being below opening capital at the latest close (`below_opening`). An account may recover and then fall again.
- Each pair in `comparisons` uses the intersection of complete starts for that horizon. `median_b_minus_a` is the median of individual paired return differences. Multiply by 100 to get percentage points.
- Overlap means that two complete windows share at least one return interval. A shared boundary close alone does not count. Historical frequencies are descriptive. Overlapping starts do not provide independent estimates of future loss probability.
