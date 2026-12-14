---
layout: default
title: "Relative Strength Ranker"
grand_parent: English
parent: Skill Guides
nav_order: 79
lang_peer: /ja/skills/relative-strength-ranker/
permalink: /en/skills/relative-strength-ranker/
generated: false
---

# Relative Strength Ranker
{: .no_toc }

Rank an explicitly declared US-stock universe using comparable adjusted prices, actual cross-sectional percentiles, and a complete coverage audit before applying watchlist filters.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API for Calculation</span>
<span class="badge badge-optional">FMP Optional</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/relative-strength-ranker.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/relative-strength-ranker){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

This skill answers "Which members of this complete population have performed most strongly?" It separates the population definition, data acquisition, ranking, and final watchlist selection.

The default is the current S&P 500 versus SPY, using split-adjusted price returns over approximately 3, 6, 9, and 12 months with weights of 40%, 20%, 20%, and 20%. The default displayed list contains 20 stocks. JSON and CSV retain every ranked stock.

The ranker also accepts the current Nasdaq-100, a provider-defined US-exchange listing universe, or a complete custom roster. It ranks eligible members first and applies requested percentile, price, trend, and high-proximity filters afterward. Filtered rows retain their original population ranks and percentiles.

**RS here means relative price performance.** It is not RSI, the official IBD RS Rating, a probability of profit, or a risk-adjusted alpha estimate. A highly ranked stock can still be falling or underperforming the benchmark.

---

## 2. Prerequisites

### Runtime and input

- Python 3.9 or later; the bundled runtime scripts use the standard library.
- A complete intended roster and daily adjusted prices for its members and benchmark.
- For the default weighted method, 253 positive finite closes on the same benchmark session dates. The 3m and 6m methods require 64 and 127 aligned closes respectively; 12m requires 253.
- A documented adjustment basis. Renaming a raw-price column to `close` does not adjust it.
- A fresh output directory for each run. All command examples below run from the **repository root**.

The standalone fetcher also needs HTTPS access and the `America/New_York` time-zone database. A full development checkout uses the repository's shared environment; end users do not need pytest to run the skill.

### Three independent data paths

| Path | What is required | What runs locally |
|---|---|---|
| Saved snapshot or normalized user data | A JSON snapshot following the input schema; verified membership, dates, and price basis | `rank_rs.py`; no network or API key |
| Standalone FMP API | `FMP_API_KEY` in the environment and entitlement to the requested FMP endpoints. The `sp500`/`nasdaq100` constituent endpoints and the `us-stocks` company screener may need a paid FMP plan (HTTP 402/403 on a Basic key); `--symbols` with a custom list avoids them | `fetch_fmp.py` creates the snapshot, then `rank_rs.py` ranks it |
| Available FMP MCP/market-data connector | Connector access and its current tool schema | The assistant prepares the same snapshot; `rank_rs.py` ranks it |

Connector access does not configure a standalone API key, and a local key does not configure a connector. Keep credentials out of chat, command arguments, snapshots, and reports.

For MCP acquisition, enumerate the entire requested roster, fetch the benchmark and every member in bounded batches, preserve complete responses, and record sanitized failures in `fetch_errors`. A successful tool response does not establish sufficient history or complete enumeration. There is no bundled "MCP fetch" CLI command.

---

## 3. Quick Start

Ask:

> Rank the entire S&P 500 against SPY and show the top 20. Preserve the full ranking and explain excluded stocks.

For a credential-free demonstration, run:

```bash
python3 skills/relative-strength-ranker/scripts/make_demo.py \
  --output reports/rs-demo/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-demo/snapshot.json \
  --output-dir reports/rs-demo/ranking \
  --top 20
```

This produces **synthetic demonstration** data for 24 fictitious symbols and a fictitious benchmark. Its weekday grid is not a real exchange calendar. It must not be presented as a current market ranking.

Open `reports/rs-demo/ranking/rs_report.md`, then inspect `rs_ranking.json` for the full population, settings, and coverage. Use a different run directory when repeating the example.

---

## 4. How It Works

### Fix the roster and dates

Save `universe.symbols` before downloading prices, including members whose downloads later fail. `universe.complete` describes enumeration of the requested population; it does not mean that every price history succeeded.

The benchmark supplies the common session grid. `as_of` must be present in the benchmark history. Every ranked stock must have a valid close on all dates required by the selected method. Missing dates, invalid prices, mixed bases, and insufficient history cause explicit exclusions; they are not replaced by zero returns or reduced weights.

The FMP fetcher resolves a calendar cutoff to the latest returned completed benchmark session. Before 17:00 US Eastern it excludes today's daily bar under a conservative EOD policy. The calculation engine expects the resulting effective session date and does not silently substitute an older session. The benchmark calendar must itself be complete: the engine cannot detect every missing benchmark session.

### Calculate comparable returns

For stock `i`, evaluation session `t`, and horizon `h`:

```text
R(i,h) = 100 * (P(i,t) / P(i,t-h) - 1)
E(i,h) = R(i,h) - R(benchmark,h)

weighted_return_pct = 0.40*R63 + 0.20*R126 + 0.20*R189 + 0.20*R252
weighted_excess_pp  = 0.40*E63 + 0.20*E126 + 0.20*E189 + 0.20*E252
```

The horizons overlap and use trading-session intervals, not calendar-month anniversaries. These weights emphasize recent performance; they are a research convention, not an optimized profitability claim.

Excess is measured in **percentage points**: a 20% stock return minus a 10% benchmark return equals 10 percentage points. It is not the return of a long/short ratio trade.

The default `split_adjusted` basis excludes dividends. `total_return` requires consistently split-and-dividend-adjusted series for stocks and benchmark. It is the provider's total-return proxy, whose methodology must remain documented.

### Assign actual population ranks

Sort eligible stocks by `weighted_return_pct`, descending. Scores rounded to 10 decimal places define ties. Tied stocks receive competition ranks such as `1, 1, 3`; alphabetical symbol order makes their display order deterministic.

For `N > 1`, let `ascending_midrank` be the average ascending position occupied by a tied group:

```text
rs_percentile = 100 * (ascending_midrank - 1) / (N - 1)
```

A unique strongest stock has percentile 100 and a unique weakest stock has 0. All-equal scores have percentile 50. With one eligible stock the percentile is `null`. Small populations are disclosed rather than assigned artificially capped percentiles.

Subtracting the same benchmark return from every stock does not change the ordering. Changing SPY to QQQ changes excess figures and excess filters, but not ranks when dates, weights, and eligibility stay identical. Different benchmark calendars can change eligibility.

### Filter only after ranking

The optional filters select from the already ranked population. `--top` is a display limit, never an acquisition limit. A missing diagnostic cannot pass a filter that requires it.

`--min-percentile 90` is inclusive, but ties and small populations mean it need not select exactly 10%. A top limit can split a tied group; the complete JSON/CSV still records equal ranks and percentiles.

---

## 5. Usage Examples

### Example 1: Current S&P 500 leaders

**Prompt:** "Show the top 20 RS stocks in the entire current S&P 500 versus SPY."

With an existing `FMP_API_KEY` environment variable:

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --universe sp500 \
  --benchmark SPY \
  --output reports/rs-sp500/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-sp500/snapshot.json \
  --output-dir reports/rs-sp500/ranking \
  --top 20
```

The fetcher resolves membership before obtaining histories. Read coverage before describing the selected stocks as leaders of the complete population.

### Example 2: US-exchange universe, top 200

**Prompt:** "Rank the whole US-listed universe and show the top 200."

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --universe us-stocks \
  --benchmark SPY \
  --workers 2 \
  --output reports/rs-us-top200/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-us-top200/snapshot.json \
  --output-dir reports/rs-us-top200/ranking \
  --top 200
```

This preset enumerates active NYSE/NASDAQ/AMEX listings with the provider's non-ETF/non-fund filters. It includes ADRs and share classes and may retain preferred shares, warrants, or other instruments if the provider classifies them that way. It is not a verified US-domiciled, common-stock-only security master; OTC listings and ETFs/funds are outside this preset.

Enumeration checks for terminal empty pages and repeated pages. A page bound or other incomplete-enumeration evidence must remain visible. Thousands of histories can require substantial provider quota. Short histories and missing data can make the final result partial even when listing enumeration is complete.

### Example 3: A complete custom list versus QQQ over 3 months

**Prompt:** "Compare every stock in my list with QQQ using the last three months."

Prepare a UTF-8 symbol list separated by commas or whitespace; `#` comments are accepted.

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --symbols-file path/to/symbols.txt \
  --universe-name "My complete watchlist" \
  --benchmark QQQ \
  --output reports/rs-custom-qqq/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-custom-qqq/snapshot.json \
  --output-dir reports/rs-custom-qqq/ranking \
  --method 3m \
  --top 30
```

The percentile describes this custom roster's eligible population. It does not become an all-market percentile.

### Example 4: Preserve original ranks while finding trend candidates

**Prompt:** "From the S&P 500 ranking, show stocks at or above the 90th percentile, above SMA200, within 15% of their highest close, and outperforming SPY."

After preparing the snapshot in Example 1:

```bash
python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-sp500/snapshot.json \
  --output-dir reports/rs-sp500-filtered/ranking \
  --min-percentile 90 \
  --min-excess-pp 0 \
  --min-price 10 \
  --above-sma200 \
  --within-high-pct 15 \
  --top 20
```

This also applies a minimum adjusted close of 10. It does not recalculate percentiles among filter survivors. The high-distance filter uses the trailing 252-session highest **adjusted close**, not an intraday high.

### Example 5: Nasdaq-100 on a dividend-adjusted basis

**Prompt:** "Rank the current Nasdaq-100 against QQQ including dividends."

```bash
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py \
  --universe nasdaq100 \
  --benchmark QQQ \
  --price-basis total_return \
  --output reports/rs-nasdaq-total-return/snapshot.json

python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-nasdaq-total-return/snapshot.json \
  --output-dir reports/rs-nasdaq-total-return/ranking \
  --top 20
```

This requires access to the dividend-adjusted endpoint and its `adjClose` field. The fetcher does not substitute price-only `close` when that field is unavailable.

---

## 6. Understanding the Output

### Files

| File | Meaning |
|---|---|
| `rs_ranking.json` | Authoritative structured result: all ranked rows, selected rows, settings, coverage, exclusions, warnings, and provenance |
| `rs_ranking.csv` | All ranked rows with original ranks, flattened diagnostics, selection flags, and scope columns |
| `rs_report.md` | Human-readable selected view and coverage/exclusion context |
| `watchlist.txt` | Selected symbols only, one per line |
| `rs_error.json` | Error diagnostics when the CLI can write them; not a successful ranking |

Keep the input snapshot with these outputs. Use fresh run directories and inspect the process exit status; a file left from an earlier run does not establish that the latest run succeeded. The output bundle does not promise a filesystem-wide or crash-proof transaction.

### Main fields

| JSON field | Interpretation |
|---|---|
| `status` | `complete` when enumeration is declared complete and no roster member is excluded; otherwise `partial` |
| `as_of`, `benchmark`, `price_basis` | Effective completed session, comparison instrument, and documented adjustment basis |
| `coverage.requested` | Deduplicated roster size after removing the benchmark itself |
| `coverage.ranked` / `excluded` | Eligible population used for ranks / members that could not be ranked |
| `coverage.passes_filters` / `displayed` | Number passing display filters / selected after the top limit |
| `coverage.ranked_pct` | `100 * ranked / requested`; does not prove complete universe enumeration |
| `coverage.universe_enumeration_complete` | Whether the intended membership enumeration was established |
| `ranking[].rank` / `rs_percentile` | Original descending competition rank / normalized 0–100 population midrank percentile |
| `weighted_return_pct` / `weighted_excess_pp` | Selected-method stock performance / benchmark difference in percentage points |
| `periods.3m`, `6m`, `9m`, `12m` | `intervals`, `return_pct`, `benchmark_return_pct`, and `excess_pp`; unavailable unused horizons can be `null` |
| `passes_filters` / `selected` / `failed_filters` | Filter result / inclusion in the top display list / named failed filters |
| `exclusions` / `fetch_errors` | Calculation eligibility reasons, plus `fetch_error` when the fetcher recorded an acquisition failure for that symbol (the report shows it as *Acquisition error*) / sanitized acquisition failures |
| `warnings` / `provenance` | Scope qualifications and acquisition evidence |

`diagnostics` contains `sma50`, `sma200`, `above_sma50`, `above_sma200`, `high_52w_close`, `pct_below_52w_high_close`, and `avg_volume20`. SMA comparisons are strictly "greater than." SMA/high diagnostics require complete corresponding benchmark-aligned windows. Average volume requires 20 valid nonnegative volume values; otherwise it is `null`.

An excluded member is not a weak performer. A `partial` ranking is provisional **among the available eligible stocks**, not proof of the complete universe's strongest stocks.

### Exit behavior

The ranker returns 0 after a successful calculation, including a partial result by default. If no stock in the roster can be ranked, it writes the outputs, prints `ZERO_RESULT_REASON=no_rankable_stocks` to stderr, and returns 1. With `--require-complete`, a partial result is written with diagnostics and returns 2. Invalid global inputs and other handled errors return 2; inspect the error and use a fresh directory for the corrected run.

The fetcher can return 0 with per-symbol failures preserved in the snapshot. Its exit status alone is not a completeness check.

---

## 7. Tips & Best Practices

- Save the complete intended roster, membership date, adjustment basis, acquisition time, and source evidence before publishing results.
- Keep provider failures in the roster. Do not improve the reported coverage by deleting unavailable symbols.
- Review extreme leaders against an independent source when prices, splits, or security identity look unusual. The engine validates structure and mathematical eligibility; it does not automatically repair price anomalies or identify every instrument type.
- Keep benchmark history complete. The ranker aligns to supplied benchmark dates rather than independently rebuilding an exchange calendar.
- Preserve the same input snapshot when comparing filters or methods. Changing membership can change the percentile denominator.
- Use `--require-complete` when downstream automation must reject partial coverage. A full listing roster may contain young listings that legitimately lack 253 sessions.
- Reduce `--workers` when provider limits require it. The fetcher has bounded retries, but no built-in resume command, persistent cache, or retry-only-failures command. A saved snapshot can be reranked without redownloading.
- Treat current constituent lists with past prices as current-membership research, not a survivorship-free backtest. `--as-of` changes the price cutoff, not historical constituent membership.
- Rank is candidate discovery, not a trade plan. No entry timing, position size, liquidity threshold, transaction costs, beta adjustment, or expected profitability is established by the score.

---

## 8. Combining with Other Skills

| Next step | Handoff | Boundary |
|---|---|---|
| VCP screening | Selected symbols in `watchlist.txt`, with the full RS JSON retained | Ask VCP to apply its own setup rules. Its current pipeline already computes actual percentiles within its full-history screened candidate population; those percentiles have a different denominator. |
| CANSLIM analysis | Selected symbols plus dated returns and benchmark excess | CANSLIM adds earnings/growth/fundamental checks. Its L component uses 3/6/12-month weights of 40/30/30 and score-band estimates, rather than this skill's default population rank. |
| Technical chart review | Symbol, effective date, SMA/high diagnostics | Review price/volume structure and execution context; a high percentile is not an entry signal. |
| Position sizing | A separately reviewed setup and defined risk | Position sizing follows a trade decision; this ranker does not produce orders. |

These are manual handoffs. `watchlist.txt` is not automatically consumed by another skill or a registered repository workflow. A VCP/CANSLIM shortlist must not be relabeled as the complete broad-market universe.

---

## 9. Troubleshooting

### No key or an endpoint entitlement error

Use a supplied snapshot or an available connector, or configure `FMP_API_KEY` outside chat for the standalone fetcher. Provider access is endpoint-specific. On a Basic (free) key, the index-constituent endpoints and the company screener can return HTTP 402/403; pass an explicit `--symbols` or `--symbols-file` roster instead. Keep an unavailable endpoint explicit rather than substituting an unrelated universe or price basis.

### Missing sessions, recent IPOs, or stale prices

The fetcher drops an invalid volume value and keeps the bar, because volume is not used for ranking. For a stock, a bar with an invalid close is left out and counted in `provenance.price_rows_dropped`. The stock is then excluded only if that session is required. An invalid benchmark close still stops the fetch, because the benchmark defines the session grid. A constituent or screener row with an invalid symbol is left out, and the universe is marked incomplete.

Read `exclusions`. Typical reasons include `insufficient_history:need_253_bars`, `missing_as_of_price`, and reasons starting with `missing_required_sessions` (for example `missing_required_sessions:1:first_2026-07-27`). Obtain the missing evidence, or publish a properly labeled partial ranking. Do not forward-fill prices, set missing returns to zero, or reweight IPOs into the weighted population.

### Empty selected list despite valid ranked rows

Inspect `coverage.passes_filters` and each row's `failed_filters`. Missing diagnostics fail their requested filter. Negative benchmark excess can exclude every name even when some percentiles are high.

### A strict run returns 2

A partial result under `--require-complete` is an intentional automation gate. The outputs still describe the available subset:

```bash
python3 skills/relative-strength-ranker/scripts/rank_rs.py \
  --input reports/rs-us-top200/snapshot.json \
  --output-dir reports/rs-us-strict/ranking \
  --top 200 \
  --require-complete
```

If the error instead concerns global input, correct the snapshot and rerun into a fresh directory. Do not infer success from pre-existing reports.

### An implausible winner or unexpected instrument

Check raw provider history, adjustment semantics, corporate actions, and security identity. The US-listing preset is not an independently audited common-stock master. The ranker has no automatic correction or quarantine command; record any evidence-based correction or exclusion in a separately documented snapshot.

### Data acquisition was interrupted

There is no `--resume` or cache-management CLI. Preserve any completed external acquisition artifacts, rebuild or complete the documented snapshot, and rerun the calculator. Repeating the standalone fetcher starts acquisition again.

---

## 10. Reference

### Ranker CLI

| Option | Default | Meaning |
|---|---|---|
| `--input` | Required | Snapshot JSON |
| `--output-dir` | Required | Fresh result directory |
| `--method` | `weighted` | `weighted`, `3m`, `6m`, or `12m` |
| `--top` | `20` | Selected display limit; complete ranking remains |
| `--min-percentile` | None | Inclusive minimum original population percentile |
| `--min-excess-pp` | None | Inclusive minimum selected-method benchmark excess |
| `--min-price` | None | Inclusive minimum adjusted evaluation close |
| `--above-sma200` | Off | Require close strictly above SMA200 |
| `--within-high-pct` | None | Maximum percent below the trailing highest adjusted close |
| `--require-complete` | Off | Return 2 if the calculated result is partial |

### FMP fetcher CLI

| Option | Default | Meaning |
|---|---|---|
| `--universe` | `sp500` | `sp500`, `nasdaq100`, or `us-stocks` |
| `--symbols` / `--symbols-file` | None | Explicit roster; mutually exclusive with each other and `--universe` |
| `--universe-name` | Automatic | Descriptive custom-roster label |
| `--benchmark` | `SPY` | Benchmark whose dates define the session grid |
| `--as-of` | Latest completed cutoff | Calendar cutoff; effective benchmark date is recorded separately |
| `--price-basis` | `split_adjusted` | `split_adjusted` or `total_return` |
| `--output` | Required | Destination snapshot |
| `--workers` | `4` | Concurrent requests, 1–8 |
| `--timeout` | `20` | Seconds per request, 1–60 |
| `--retries` | `2` | Bounded retries, 0–3 |
| `--page-size` | `1000` | Requested screener page size, 1–1000 |
| `--max-pages` | `30` | Per-exchange page bound, 1–100; hitting it leaves enumeration incomplete |
| `--max-benchmark-lag-days` | `4` | Maximum calendar-day lag before cutoff, 0–7 |

`make_demo.py` requires `--output`; optional `--with-exclusions` adds one short-history and one missing-session synthetic example.

Inspect the installed version's help when updating:

```bash
python3 skills/relative-strength-ranker/scripts/rank_rs.py --help
python3 skills/relative-strength-ranker/scripts/fetch_fmp.py --help
python3 skills/relative-strength-ranker/scripts/make_demo.py --help
```

### Sources and detailed contracts

- [Skill instructions](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/SKILL.md)
- [Input/output schema](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/input-schema.md)
- [Methodology and tie conventions](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/methodology.md)
- [Data acquisition paths](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/data-sources.md)
- [Broad-universe data quality review](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/relative-strength-ranker/references/data-quality.md)
- [FMP EOD documentation](https://site.financialmodelingprep.com/developer/docs/stable/historical-price-eod-full) and [adjustment FAQ](https://site.financialmodelingprep.com/faqs?code=chart)
- [Existing VCP RS calculator](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/vcp-screener/scripts/calculators/relative_strength_calculator.py) and [CANSLIM leadership calculator](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/canslim-screener/scripts/calculators/leadership_calculator.py)
