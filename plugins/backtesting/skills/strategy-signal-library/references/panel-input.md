# Daily data for `signal-study/v1`

Use the `panel` object in [the fictional study](../assets/example/study.json) as a starting point. Use an independent session grid and an immutable dataset revision. A file pin consists of `path` relative to the study and the lowercase `sha256` of its exact bytes. Each local input may be up to 64 MiB. Use regular files under the study directory without symbolic links or parent traversal.

| Panel field | Required declaration |
|---|---|
| `scope` | `single` for one supplied instrument, `independent` for multiple separate series, or `historical_universe` for a dated stock universe. |
| `calendar` | One identifier matching the blueprint clock and OHLCV contract. The grid supplies actual sessions, including any early closes. |
| `price_basis` | `raw`, `split_adjusted` or `split_and_dividend_adjusted`. Use consistent prices and share volumes throughout. |
| `source_revision` | A stable identifier for the supplied vintage. A correction requires a separate vintage and accurate publication times. |
| `sessions`, `observations` | File pins for the two UTF-8 CSVs below. Include each listed column exactly once, in any order. |

Identifiers for the calendar, revision and security use up to 96 ASCII letters, digits, underscores, dots, colons or hyphens and start with a letter or digit. The date format is `YYYY-MM-DD`. Every timestamp requires seconds, optional milliseconds or microseconds, and an explicit offset such as `2025-03-10T16:05:00-04:00` or UTC `2025-03-10T20:05:00Z`.

## Session grid

[Example sessions](../assets/example/sessions.csv) use the columns `date,observed_at,decision_at`. Supply one row per scheduled session in increasing order. Both instants must fall on that local date. Supply grid times in UTC with `Z` or use the local UTC offset valid in the blueprint's IANA timezone on that day. The fictional grid changes from −05:00 to −04:00 across the March weekend. Python must have that timezone available.

The decision must be at or after the scheduled observation and before the next session's observation. The earliest fill convention is the next scheduled open. Preserve a scheduled date even if all its observations are missing. Omitting a session changes every subsequent lag and window.

## Observations

[Example bars](../assets/example/bars.csv) use these columns.

```csv
date,security_id,open,high,low,close,volume,observed_at,available_at,price_basis,source_revision
```

- Use a stable security ID through symbol changes. Dates must be unique and increasing per ID. Different IDs may be interleaved.
- Supply finite positive OHLC prices with open and close between low and high. Volume allows an observed zero. Leave out the row for a missing bar. Each bar must match its scheduled observation instant, declared price basis and source revision.
- Set `available_at` to the earliest instant the complete bar in this revision could be used, including publication and ingestion lag. It may equal or follow `observed_at`. It may use any explicit offset. Data that arrived after a decision can enter a later window once published. The earlier decision stays unknown when it needs that bar.
- Keep the grid within 100,000 sessions and 200,000 session–instrument cells including missing bars. The study may impose tighter limits based on feature and condition counts.

## Historical membership and evidence

The `single` and `independent` modes leave `universe_coverage` as `unverified`. They support research on the supplied series only. Selecting today's survivors cannot establish historical membership.

For `historical_universe`, add three fields to `panel`.

1. Pin `membership`, a UTF-8 CSV with `security_id,start_date,end_date,industry`. Supply inclusive, nonoverlapping intervals, up to 200,000 rows. Leave an ongoing interval's end blank. Include a point-in-time industry. Every observed ID needs a dated interval on the grid, and every active member needs observations. Only members receive output rows. Known price history before inclusion can warm an indicator.
2. Run data-quality-checker on the **same bytes** for calendar, observations and membership, with a security master and a `research_panel` 1.0 manifest. Use point-in-time membership and the same first and last grid dates and adjustment basis. Its clock must use `close`, `same_day_close`, the grid timezone, the column `available_at` and a single local decision time in whole minutes matching every row. Pin the resulting JSON as `quality_report`.
3. Set `check_hash` to the expected identity of the reviewed check. Require checker 1.2.0, `research_panel_check` 1.0, `PASS` or `WARN`, no gate flags, no skipped checks and no blocking findings. The loader recomputes the input and check hashes and reconciles per-date coverage against the roster. Resolve any inconsistent membership or delisting dates upstream.

The checker uses the first occurrence of a repeated local time when clocks fall back. For each date the four integer counts must match the roster and observations, and the coverage ratio must match the fraction of expected members observed, rounded to six decimal places. The checker blocks late bars for a historical universe. Use `single` or `independent` to study how late arrivals affect individual decisions.

`quality_status` and `quality_warnings` describe the upstream check. Even with `universe_coverage` set to `structurally_checked`, `provider_verified` stays false. The local checks cannot prove the source's claims about history, publication times, adjustments, calendar completeness or provider revisions. Preserve the reviewed report and its pins independently.

## Data identity

`data_sha256` covers the scope, calendar, timezone, price basis, source revision and the pinned session, observation and applicable membership digests. It excludes file paths, quality evidence and rule definitions. Historical coverage records `quality_report_sha256` and `check_hash` separately. Keep these identifiers alongside the panel and catalog digests when handing off results.
