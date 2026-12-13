---
layout: default
title: "Breakout Breadth Analyzer"
grand_parent: English
parent: Skill Guides
nav_order: 81
lang_peer: /ja/skills/breakout-breadth-analyzer/
permalink: /en/skills/breakout-breadth-analyzer/
generated: false
---

# Breakout Breadth Analyzer
{: .no_toc }

Measure how often recent US-stock breakouts to a new 63-session high still showed a gain after costs five sessions later. The reading is computed from information available before the open of a chosen trading day.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API for Calculation</span>
<span class="badge badge-optional">FMP Optional</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/breakout-breadth-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/breakout-breadth-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

This skill answers one question: "Is the market currently rewarding stocks that break out to new highs?" It computes the breakout success rate (series `s5_20`):

- An **event** is a US stock whose close is strictly above the highest intraday high of the previous 63 sessions.
- The hypothetical buy is the next session's open. The outcome is the close five sessions after the event. A one-way cost of 10 bps is applied on each side.
- For a trading day D, every event whose outcome was fixed on D-20 to D-1 is pooled. The rate is wins divided by valid events, and it is compared with the previous 20 sessions (D-40 to D-21).

The rule set reproduces the reference series from the Alpha Discovery Lab 08 research. The rate is a share of past events. It is not the probability that the next breakout will rise, it is not a buy or sell signal, and 50% is not a break-even line, because gain and loss sizes are not measured.

The skill is registered as `experimental`. It does not place orders or change any strategy automatically.

---

## 2. Prerequisites

| Item | Requirement |
|---|---|
| Python | 3.9+ with `pandas-market-calendars` (the repository's shared exchange calendar). `pandas` plus a Parquet engine such as `pyarrow` only for Parquet input |
| API key | None for the offline paths. `FMP_API_KEY` only for the daily FMP update |
| Data | One of: a research events CSV with a calendar; daily bars with point-in-time universe snapshots and a calendar; or an FMP universe choice |

```bash
pip install -r skills/breakout-breadth-analyzer/requirements.txt
```

---

## 3. Quick Start

Run the bundled synthetic sample. It needs no network and no API key.

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --daily-bars skills/breakout-breadth-analyzer/assets/sample/daily_bars.csv \
  --universe skills/breakout-breadth-analyzer/assets/sample/universe.csv \
  --calendar skills/breakout-breadth-analyzer/assets/sample/calendar.csv \
  --output-dir reports/
```

Without `--as-of`, the session after the last data date is used, which is 2025-07-21 for the sample. The sample is invented data drawn with a rising drift, so its numbers say nothing about the market.

---

## 4. How It Works

### Input paths

| Path | Flags | Notes |
|---|---|---|
| Research reproduction | `--events` and `--calendar` | Events CSV with `security,symbol,signal,close,pivot,open,c5`. Offline |
| Local daily bars | `--daily-bars`, `--universe`, `--calendar` | Bars `date,security_id,symbol,open,high,close`; snapshots `snapshot_date,security_id,symbol`. Offline |
| Daily FMP update | `--fmp` plus `--universe`, `--current-constituents` or `--current-symbols-file` | Needs `FMP_API_KEY`. Bars are cached and topped up incrementally |

### Rules

| Item | Rule |
|---|---|
| Event day t | Close strictly above the maximum intraday high of the previous 63 sessions. All 63 highs must be valid |
| Re-detection | The same security is adopted again only 20 or more sessions after its last adopted event. Rejected days do not restart the count |
| Universe | A snapshot dated t applies to signals after t, up to and including the next snapshot date |
| Success | `close[t+5] * 0.999 > open[t+1] * 1.001`. A tie is a failure |
| Window for D | Events whose outcome session is D-20 to D-1, each counted once. Daily rates are never averaged |

### Point-in-time and quality checks

- Nothing dated D or later can change the value for D. The value for the session after the last data date is read directly from the window, without an extra shift.
- The calendar is checked against the exchange sessions. A weekend or holiday `--as-of` is an error that names the nearest sessions.
- Missing prices exclude an event and are counted. They are never filled from a neighbouring day.
- A market-wide data gap must not look like "zero events". With daily bars the tool measures price coverage over every session that can affect D. If any session falls below the limit, the status is `DATA_INCOMPLETE`.
- FMP series are anchored at a fixed date, `--anchor`, so the 20-session re-detection count does not depend on the run date or cache age.

---

## 5. Usage Examples

### Example 1: Research reproduction for one date

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --events "$ADL08/p8/breakouts.csv" --calendar "$ADL08/p8/spy.csv" \
  --as-of 2022-06-15 --output-dir reports/bsr
```

With the research package, this gives 84 wins out of 201 valid events, 41.79%, status `BELOW_50`.

### Example 2: A daily history from local bars

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --daily-bars skills/breakout-breadth-analyzer/assets/sample/daily_bars.csv \
  --universe skills/breakout-breadth-analyzer/assets/sample/universe.csv \
  --calendar skills/breakout-breadth-analyzer/assets/sample/calendar.csv \
  --from 2025-06-12 --to 2025-06-17 --output-dir reports/
```

### Example 3: Daily FMP update with your own snapshots

```bash
python3 skills/breakout-breadth-analyzer/scripts/analyze_breakout_breadth.py \
  --fmp --universe universe_snapshots.csv --universe-name my_universe \
  --output-dir reports/
```

A current constituent list, such as `--current-constituents sp500`, is accepted only as an explicit choice. It applies today's membership to the whole history, so delisted stocks are missing. The output carries a survivorship-bias warning.

### Example 4: Natural-language requests

- "How often have US stock breakouts followed through lately?"
- 「最近のブレイクアウト成功率を見て。今朝は何件中何件が成功？」

---

## 6. Understanding the Output

Each run writes `breakout_breadth_<series>_<date>.json`, `.md`, and `breakout_breadth_history_<series>_<from>_<to>.csv`.

| Status | Condition | Research multiplier |
|---|---|---|
| `AT_OR_ABOVE_50` | n ≥ 30 and rate ≥ 50% | 1.0 |
| `BELOW_50` | n ≥ 30 and rate < 50% | 0.5 |
| `INSUFFICIENT_DATA` | n < 30, fewer than 25 sessions (20-session window plus the 5-session outcome horizon), or history shorter than the detection warm-up | null |
| `DATA_INCOMPLETE` | Price coverage gap, download failures over the limit, or a benchmark missing a session | null |

- `rate` is between 0 and 1, and `change_pp` is in percentage points. Null means "not computable", for example n = 0. `previous_rate` and `change_pp` stay null until 45 sessions are available, because the previous window needs 40 sessions plus the 5-session outcome horizon.
- Input column names must be unique after surrounding spaces are removed. A file with a repeated column name stops with exit 2, so that one copy cannot silently overwrite the other.
- `excluded` counts events dropped for bad prices. `unconfirmed` counts events signalled but not yet decided at D's open.
- The research multiplier is a research output for sizing new purchases only. It never applies to existing holdings. `--simulation-reproduction` replays the research rule that returned 1.0 when n < 30. It never rewrites the observed rate.
- With an events-only input, `data_through` is null unless `--events-through` states how far the file is complete.

---

## 7. Tips & Best Practices

- Read the status and warnings before the numbers. With 1 to 29 events, treat the rate as reference only.
- Prefer point-in-time universe snapshots. Different universes are different series (`s5_20__<name>`). Do not compare their numbers with the research series.
- Keep the cache between runs. Later FMP runs fetch only new sessions.
- Do not change the default rules because another setting backtested better.

---

## 8. Combining with Other Skills

| Skill | How they fit together |
|---|---|
| [Market Breadth Analyzer]({{ '/en/skills/market-breadth-analyzer/' | relative_url }}) | Measures participation with moving averages. This skill measures whether breakouts actually follow through |
| [VCP Screener]({{ '/en/skills/vcp-screener/' | relative_url }}) and [Breakout Trade Planner]({{ '/en/skills/breakout-trade-planner/' | relative_url }}) | Find and plan single-stock breakouts. This reading gives market context for sizing those new entries |
| [CANSLIM Screener]({{ '/en/skills/canslim-screener/' | relative_url }}) and [Relative Strength Ranker]({{ '/en/skills/relative-strength-ranker/' | relative_url }}) | Candidate lists can be read against the current breakout regime |

These are manual combinations. The skill is not wired into any workflow.

---

## 9. Troubleshooting

| Symptom | Action |
|---|---|
| `as_of ... not a trading session` | Use one of the sessions named in the message |
| `as_of ... beyond the data` | Update the data, or use the session right after the last data date |
| `does not match the exchange calendar` | The calendar has a holiday or lacks a session. Rebuild it from exchange sessions |
| `DATA_INCOMPLETE` | Fetch again and check `fetch.failures`, then rerun. Do not report a multiplier |
| `series_anchor_mismatch` | The cache uses another anchor date. Use a new `--universe-name` or delete that cache directory |
| HTTP 429 from FMP | The client retries and logs it. Lower `--workers`, raise `--min-interval`, or set `--max-requests` |
| `pandas-market-calendars` missing | Install `requirements.txt`. The tool exits with code 2 and names the file |

---

## 10. Reference

| File | Contents |
|---|---|
| `SKILL.md` | Paths, workflow, reading the result, failure handling |
| `references/methodology.md` | Exact rules, quality rules, research background and limits |
| `references/input-schema.md` | Input and output schemas |
| `scripts/analyze_breakout_breadth.py` | CLI |
| `scripts/reconcile_research.py` | Recomputes the series from the research package and compares it with `rates.csv` |
| `assets/sample/` | Synthetic bars, snapshots and calendar |

Verification at release: the research series was recomputed from 56,720 events on 2,955 securities. All 1,741 sessions from 2020-01-02 to 2026-12-04 matched `rates.csv`, with no count mismatch and a maximum rate error of 0. Daily-bar detection was verified with synthetic data only, because the research package has no daily bars or point-in-time universe. The FMP path is covered by mocked tests, plus a few live requests that confirmed split-adjusted bars.
