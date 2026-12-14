# Offline Snapshot Input (`--input-dir`)

Run `ftd_detector.py` without an FMP API key by saving the same data to files
first. This is for environments where the FMP connector (an MCP server named
`FMP` in a Claude conversation) can fetch data but Python scripts cannot reach
the API with a key.

The analysis is identical: `scripts/snapshot_client.py` returns the same shapes
as `FMPClient` (newest-first `{"symbol", "historical": [...]}` dicts and quote
lists), and the state machine, post-FTD checks and report writers are unchanged.

## Directory layout

`<SYMBOL>` is the exact FMP symbol, caret included (`^GSPC`, `^IXIC`, `QQQ`).

```
<input-dir>/
  history/^GSPC.csv      # required
  history/^IXIC.csv      # Nasdaq Composite (or history/QQQ.csv with --nasdaq-symbol QQQ)
  quote/^GSPC.json       # optional; without it the latest close is the current price
  quote/^IXIC.json       # optional
```

A history file is either CSV or JSON, never both for one symbol.

### History CSV (preferred: smallest to write)

```
date,open,high,low,close,volume
2026-12-04,7351.69,7372.14,7269.2,7297.07,4973020000
2026-12-03,7356.76,7421.78,7345.47,7405.98,5473540000
```

- Required columns: `date` (YYYY-MM-DD), `close`. The FTD model also reads
  `low` and `volume` on every replayed bar; `open` and `high` are used by some
  checks. Write all six.
- Optional numeric columns kept as-is: `adjClose`, `change`, `changePercent`, `vwap`.
- An optional `symbol` column is allowed. If any row names another symbol
  (BRK-B and BRK.B count as the same), the file is ignored like a JSON file for
  another symbol. A blank cell counts as the file's own symbol.
- Rows may be newest-first or oldest-first; the client sorts them.
- Copy values exactly as the connector returned them. Do not round.

### History JSON

The FMP EOD response saved verbatim also works: the stable flat list
(`[{"symbol": "^GSPC", "date": ..., "open": ..., ...}, ...]`, what the
connector returns), the v3 object (`{"symbol": ..., "historical": [...]}`), or
`historicalStockList`. Rows for another symbol are ignored.

### Quote JSON

The FMP quote response saved verbatim: a list (`[{"symbol": "^GSPC", "price": ...}]`)
or a single object. Only `price` is read, and it must be a positive finite
number: `null`, a string, `true`/`false`, `NaN`/`Infinity`, zero, a negative
number or a missing `price` stops the run (see below). Delete the quote file
to use the latest close instead.

## Validation

| Problem in a file | Result |
|-------------------|--------|
| File missing | Same as a failed API request (S&P 500 missing stops the run; Nasdaq missing runs S&P-only) |
| Blank cell or JSON `null` | Field stays missing (never 0); the skill's data-gap handling reports it |
| Value not a finite number, date not YYYY-MM-DD, invalid JSON, a JSON row that is not an object, a CSV row with more cells than columns, a repeated CSV column, a quote entry that is not an object | Exit 1 naming the file and line |
| Two different bars for one date | Exit 1 naming the date |
| Quote file present but `price` unusable | Exit 1 naming the file and `price` (no fallback, no report) |
| Same bar twice | Collapsed to one |
| CSV and JSON for one symbol | Exit 1 (ambiguous) |

The console prints each symbol's latest bar date and warns when it is more
than 4 days old, and notes when a file has fewer sessions than the API run
replays (500). The JSON report records the source under
`metadata.data_source` (`mode: offline_snapshot`, files read, latest bar per
symbol); the Markdown header shows "Data source: Offline snapshot".

## How many sessions

The API run replays 500 sessions. A shorter file is accepted, but the replay
then starts later and cycles older than the file are not seen. Include at
least the whole current correction and its preceding high plus 60 sessions
(the minimum clean replay). One year (about 250 sessions) covers most cases.

## Fetching with the FMP connector

| File | Connector call |
|------|----------------|
| `history/^GSPC.csv` | `indexes` / `index-historical-price-eod-full`, `symbol=^GSPC`, `from_date`, `to_date` |
| `history/^IXIC.csv` | same, `symbol=^IXIC` |
| `history/QQQ.csv` | `chart` / `historical-price-eod-full`, `symbol=QQQ` |
| `quote/^GSPC.json` | `indexes` / `index-quote`, `symbol=^GSPC` (or `quote` / `quote`) |

Write only the six CSV columns from each returned row; the connector's
`change`, `changePercent` and `vwap` are not needed by this skill.
