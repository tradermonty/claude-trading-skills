---
name: breakout-breadth-analyzer
description: Measure how often recent US-stock 63-session high-update breakouts kept a gain five sessions later (the breakout success rate, series s5_20), pooled over a 20-session window and compared with the previous 20 sessions. Use when the user asks "how often have breakouts followed through lately", "is the market friendly to buying new highs", "ブレイクアウト成功率", "高値更新の成功率", "今朝は何件中何件が成功", "2022年6月15日の寄り前に分かっていた成功率", or wants a market-wide breakout regime reading before sizing new VCP, RS, CAN SLIM or similar entries. Support a research-events CSV, local daily bars plus point-in-time universe snapshots, and a daily FMP update. Do not use for MA-based participation (market-breadth-analyzer), single-stock breakout detection (vcp-screener, breakout-trade-planner) or buy/sell advice.
---

# Breakout Breadth Analyzer

Answer one question: "Among US stocks that recently closed above their 63-session intraday high, how many still showed a gain, after costs, five sessions later?" The result is a market-wide regime reading computed before the open of a chosen trading day D. Run the bundled Python and explain its output; never compute the numbers by hand.

## What the number is and is not

- It is the share of past events that won, pooled over the events whose outcome was fixed on D-20 .. D-1. Each event counts once.
- It is not the probability that the next breakout rises, not a buy or sell signal, and 50% is not a break-even line because gain size and loss size are not measured.
- It is not a moving-average participation measure. Use `market-breadth-analyzer` or `uptrend-analyzer` for that. It is not a single-stock detector; use `vcp-screener` or `breakout-trade-planner` for individual setups.
- The optional research multiplier (1.0 or 0.5) is a research output for sizing new purchases only. Never reduce existing holdings from it.

## Inputs

Every path needs `pandas-market-calendars` (see requirements.txt) for the exchange calendar; `pandas` is optional and only for Parquet input.


Pick exactly one path. Read `references/input-schema.md` for column definitions and `assets/sample/` for a small synthetic example.

| Path | Flags | Needs |
|---|---|---|
| Research reproduction | `--events E.csv --calendar C.csv` | `security,symbol,signal,close,pivot,open,c5` events and a `date` calendar. No network. |
| Local daily bars | `--daily-bars B.csv\|.parquet --universe U.csv\|.parquet --calendar C.csv` | Bars `date,security_id,symbol,open,high,close`, snapshots `snapshot_date,security_id,symbol`. No network. Parquet needs the optional pandas and a Parquet engine such as pyarrow. |
| Daily FMP update | `--fmp` plus one of `--universe U.csv`, `--current-constituents sp500\|nasdaq100`, `--current-symbols-file F` | `FMP_API_KEY` in the environment. |

A current constituent list is an explicit opt-in. It applies today's membership to the whole history, so delisted names are missing (survivorship bias). The tool prints that warning and writes it to JSON and Markdown. Prefer a point-in-time `--universe` snapshot file.

FMP series are anchored at a fixed date (`--anchor`, default 2020-01-02, stored in `<cache-dir>/<series>/_series.json`). Every run re-detects from the anchor, so the 20-session cooldown never depends on the run date. The default cache directory is `.cache/breakout-breadth-analyzer`. `--min-interval` (default 0.2 s) spaces request starts; `--events-through D` states how far an events file is complete.

Give a different universe its own name with `--universe-name`; it then gets its own series (`s5_20__<name>`) and its own cache directory. Never mix numbers from different universes.

## Workflow

1. Choose the path and D. `--as-of D` is evaluated before the open of D, so data through D-1 is enough. Without `--as-of` the next session after the data is used. Use `--from A --to B` for a daily history.
2. Run the analyzer with an absolute or relative `--output-dir` (default `reports/`):

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --daily-bars skills/breakout-breadth-analyzer/assets/sample/daily_bars.csv \
  --universe skills/breakout-breadth-analyzer/assets/sample/universe.csv \
  --calendar skills/breakout-breadth-analyzer/assets/sample/calendar.csv \
  --output-dir reports/
```

```bash
# Research reproduction (external events and calendar files)
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --events "$ADL08/p8/breakouts.csv" --calendar "$ADL08/p8/spy.csv" \
  --as-of 2022-06-15 --output-dir reports/bsr
```

```bash
# Daily update; the cache makes later runs fetch only new sessions
FMP_API_KEY=... python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --fmp --universe universe_snapshots.csv --universe-name my_universe --output-dir reports/
```

3. Read the status and warnings first, then the numbers. Outputs: `breakout_breadth_<series>_<date>.json` (machine use), `.md` (people), and `breakout_breadth_history_<series>_<from>_<to>.csv`.
4. Report in this order: market (US stocks, regular sessions), as-of date, data-through date, last finalised day, wins / valid events, rate, change versus the previous 20 sessions in percentage points, status. If the status is not a normal one, give the reason before any number.

## Reading the result

| status | Meaning | research_multiplier |
|---|---|---|
| `AT_OR_ABOVE_50` | n >= 30 and rate >= 50% | 1.0 |
| `BELOW_50` | n >= 30 and rate < 50% | 0.5 |
| `INSUFFICIENT_DATA` | n < 30, or fewer than 25 calendar sessions (20-session window plus the 5-session outcome horizon), or the history is shorter than the detection warm-up | null (1.0 only with `--simulation-reproduction`) |
| `DATA_INCOMPLETE` | market-wide price gap, download failures above the limit, or stale benchmark | null, always |

- `n` counts valid events only. `excluded` counts events dropped for a missing, non-finite or non-positive price. `unconfirmed` counts events signalled but not yet decided at D's open. Excluded and unconfirmed events are never filled from neighbouring prices.
- `rate` is 0..1 and `change_pp` is in percentage points. Null means "not computable", for example n = 0 or a previous window without enough history. With 1 to 29 events show the rate as reference only.
- `--simulation-reproduction` replays the research rule where n < 30 returns a multiplier of 1.0. It never rewrites the observed rate to 50% and never hides `DATA_INCOMPLETE`.
- DATA_INCOMPLETE is a hard gate over the 128 sessions before D; older low-coverage sessions and late-starting securities only raise warnings. Report those warnings.
- The events-only path cannot observe market-wide coverage. Say so; do not present an empty window as a confirmed absence of breakouts.

## Failure handling

| Symptom | Action |
|---|---|
| `as_of ... not a trading session` | Use one of the two sessions named in the message. |
| `as_of ... beyond the data` | Update the data or use the next session after the last data date. |
| `DATA_INCOMPLETE` | Fetch again, check the failed symbols in `fetch.failures`, then rerun. Do not report a multiplier. |
| `conflicting duplicate` | Fix the source file; the tool refuses to guess between contradictory rows. |
| Parquet input error | Install `pandas` plus a Parquet engine such as `pyarrow` (only `pandas` is declared in requirements.txt), or convert to CSV. |
| `does not match the exchange calendar` | The supplied calendar has a holiday or lacks a session. Rebuild it from real exchange sessions. |
| `series_anchor_mismatch` | The FMP cache is anchored at another date. Use `--universe-name` for a new series or delete the cache directory. |
| FMP errors or HTTP 429 | The client retries with backoff and logs it. Wait, lower `--workers`, or set `--max-requests`. Cached symbols are not refetched. |

## Verify against the research package

`scripts/reconcile_research.py <research_dir>` recomputes the series from `breakouts.csv` and `spy.csv` and compares every date with `rates.csv` (n exact, rate within 1e-12). It reads the external directory only; nothing is copied into the repository.

## Resources

- `references/methodology.md`: exact rules, research background and limits, data caveats.
- `references/input-schema.md`: input and output schemas.
- `assets/sample/`: synthetic bars, snapshots and calendar for a quick run. The data is invented and says nothing about the market.
- Tests: `python3 -m pytest skills/breakout-breadth-analyzer/scripts/tests -q`.

CLI exit codes are 0 for success, 1 for data, network or file errors, and 2 for usage errors or a missing dependency. Missing dependencies include a requirements.txt hint.
