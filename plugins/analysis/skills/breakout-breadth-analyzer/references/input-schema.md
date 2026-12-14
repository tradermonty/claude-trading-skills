# Input and Output Schemas

All dates are ISO `YYYY-MM-DD` trading dates in America/New_York. Prices are split-adjusted and not dividend-adjusted, and every series of a run must use the same adjustment. Column order is free; extra columns are ignored. CSV or, for the three table inputs, Parquet.

## Research events (`--events`)

| Column | Meaning |
|---|---|
| `security` | Stable security id; a ticker change keeps the id |
| `symbol` | Ticker at the signal |
| `signal` | High-update day t, a calendar session |
| `close`, `pivot` | Close on t and the prior 63-session high |
| `open` | Open of t+1, the hypothetical buy |
| `c5` | Close of t+5; blank or non-positive excludes the event |

The same `(security, signal)` twice is collapsed when the values are identical and an error when they differ. A signal after the calendar end is set aside; a signal on a non-session inside the calendar is an error.

## Calendar (`--calendar`)

`date` column, one row per regular session. The tool does not close gaps: a missing session is a missing session, so supply the exchange calendar (for example benchmark-ETF dates), not the dates of a thin data file.

## Daily bars (`--daily-bars`)

`date, security_id, symbol, open, high, close`. Blank, non-finite or non-positive prices make the bar unusable for detection; the session stays in the grid. Identical duplicate rows are collapsed, contradictory ones raise an error.

## Universe snapshots (`--universe`)

`snapshot_date, security_id, symbol`. One row per member per snapshot, normally the month-end list already filtered by your selection rules. A snapshot dated t applies to signals on sessions after t, up to and including the next snapshot date. Two symbols for one id in a snapshot, or one symbol on two ids in a snapshot, is an error.

## JSON output

| Field | Type | Notes |
|---|---|---|
| `schema_version` | int | 1 |
| `series` | str | `s5_20`, or `s5_20__<universe>` for other universes |
| `as_of` | date | D, evaluated before the open |
| `data_through` | date or null | Last session of data used (D-1 at most) |
| `universe` | object | `name`, `kind`, `point_in_time`, `survivorship_bias`, counts |
| `parameters` | object | lookback 63, cooldown 20, horizon 5, window 20, one-way cost 10 bps, min_n 30, threshold 0.5, coverage and failure limits |
| `window_start`, `window_end` | date or null | First and last finish session pooled (D-20, D-1) |
| `wins`, `losses`, `n` | int | n = wins + losses, valid events only |
| `excluded` | int | Events in the window dropped for bad prices |
| `unconfirmed` | int | Signalled before D, outcome known only after D's open |
| `rate`, `previous_rate` | float 0..1 or null | Not rounded |
| `previous_n`, `change_pp` | int, float or null | Change in percentage points |
| `status` | str | `AT_OR_ABOVE_50`, `BELOW_50`, `INSUFFICIENT_DATA`, `DATA_INCOMPLETE` |
| `research_multiplier`, `multiplier_mode` | float or null, str | `normal` or `simulation_reproduction` |
| `history_insufficient`, `incomplete_reasons` | bool, list | Why a status is not normal |
| `warnings` | list | Human-readable notes |
| `fetch` | object or null | Requests, retries, rate limits, cache hits, failures (FMP path) |
| `provenance` | object | Data source, universe method, last bar date, counts. Items the input cannot observe are null |
| `history` | list | One row per requested date; same columns as the history CSV |

## History CSV

`date, series, status, wins, losses, n, excluded, unconfirmed, rate, previous_rate, change_pp, research_multiplier, window_start, window_end, history_insufficient`. Empty cells are null.

## Example

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --daily-bars skills/breakout-breadth-analyzer/assets/sample/daily_bars.csv \
  --universe skills/breakout-breadth-analyzer/assets/sample/universe.csv \
  --calendar skills/breakout-breadth-analyzer/assets/sample/calendar.csv \
  --from 2025-06-12 --to 2025-06-17 --output-dir reports/
```

The bundled sample is synthetic (60 invented securities, 135 sessions from 2025-01-02 to 2025-07-18) and was drawn with a rising drift, so its rate is high by construction. Without `--as-of` the next session, 2025-07-21, is used and gives 19 wins out of 32 valid events and `AT_OR_ABOVE_50`.
