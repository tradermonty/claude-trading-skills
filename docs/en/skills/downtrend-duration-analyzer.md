---
layout: default
title: "Downtrend Duration Analyzer"
grand_parent: English
parent: Skill Guides
nav_order: 11
lang_peer: /ja/skills/downtrend-duration-analyzer/
permalink: /en/skills/downtrend-duration-analyzer/
---

# Downtrend Duration Analyzer
{: .no_toc }

Analyze historical downtrend durations and generate interactive HTML histograms showing typical correction lengths by sector and market cap.
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP Required</span>

[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/downtrend-duration-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

Analyze historical price data to identify downtrend periods (peak-to-trough) and build statistical distributions of correction durations. Generate interactive HTML visualizations with histograms segmented by sector and market cap to help traders understand typical recovery timeframes and set realistic expectations for mean reversion strategies.

---

## 2. When to Use

- Trader asks about typical correction lengths for a sector or market cap tier
- User wants to understand historical drawdown recovery times
- Building mean reversion or pullback strategies that need realistic holding period estimates
- Comparing correction behavior across different market segments
- Setting stop-loss timeouts or position holding period limits

---

## 3. Prerequisites

- Python 3.9+
- FMP API key (set `FMP_API_KEY` environment variable or use `--api-key`). The stock universe comes from the company screener, which the free FMP plan does not include (HTTP 402/403); a plan that includes it is required (see [FMP plans]({{ '/en/getting-started/' | relative_url }}#fmp-plans))
- Required packages: `requests`, `pandas`, `numpy` (standard data analysis stack)

---

## 4. Quick Start

The generated FMP client calls `/stable/company-screener` and
`/stable/historical-price-eod/full` only. A legacy-only plan can no longer use
the removed v3 fallback. The stock filters and explicit historical date range
are unchanged; stable flat OHLCV rows are sorted oldest first without a row
limit. Empty history stays empty, and malformed history is reported and skipped
without filling missing prices. One HTTP session is reused for the run and
closed on exit. Shared transport adds 0.3-second pacing, one 60-second retry on
HTTP 429, and one retry on malformed JSON; credentials are redacted in errors.

Reports carry the shared top-level `evaluation_coverage` block (#711). A symbol
is evaluated when its history has enough bars for the peak/trough windows. Empty
or short histories are `insufficient_history`, and failures are `rate_limited`,
`plan_gated`, `provider_error` or `invalid_data`. A second HTTP 429 (daily
limit) or an HTTP 401/402/403 on history stops the run at that symbol, and the
symbols after it are `not_requested`. If nothing was evaluated by then, the run
exits 1 without a report. Otherwise the report is written with verdict
`partial`. Other failures are counted and the run goes on. Read the verdict
before the statistics: exit 0 means the report was written, not that every
symbol was evaluated.

`--peak-window` and `--trough-window` independently set the number of trading
days on each side of a candidate and must be positive integers. Evaluation needs
at least `2 * max(peak_window, trough_window) + 1` bars. Analyses made before
the fix for #956 with different windows used the peak window for both: rerun
those analyses rather than only regenerating the HTML.

```bash
python3 skills/downtrend-duration-analyzer/scripts/analyze_downtrends.py \
  --sector "Technology" \
  --lookback-years 5 \
  --output-dir reports/
```

---

## 5. Workflow

### Step 1: Fetch Historical Price Data

Run the analysis script to fetch OHLC data for a universe of stocks and identify downtrend periods.

```bash
python3 skills/downtrend-duration-analyzer/scripts/analyze_downtrends.py \
  --sector "Technology" \
  --lookback-years 5 \
  --output-dir reports/
```

### Step 2: Analyze Downtrend Durations

The script automatically:
1. Identifies local peaks and troughs using rolling window analysis
2. Calculates duration (trading days) and depth (% decline) for each downtrend
3. Segments results by sector and market cap tier (Mega, Large, Mid, Small)
4. Computes summary statistics (median, mean, percentiles)

### Step 3: Generate Interactive HTML Visualization

```bash
python3 skills/downtrend-duration-analyzer/scripts/generate_histogram_html.py \
  --input reports/downtrend_analysis_*.json \
  --output-dir reports/
```

This creates an interactive HTML file with:
- Histogram of downtrend durations
- Filters for sector and market cap
- Hover tooltips with percentile information
- Summary statistics table

### Step 4: Review Distribution Insights

Load the generated markdown report to interpret the findings:
- **Short corrections (5-15 days)**: Typical pullbacks within uptrends
- **Medium corrections (15-40 days)**: Standard sector rotations
- **Extended corrections (40+ days)**: Trend changes or bear markets

---

## 6. Resources

**References:**

- `skills/downtrend-duration-analyzer/references/downtrend_methodology.md`

**Scripts:**

- `skills/downtrend-duration-analyzer/scripts/analyze_downtrends.py`
- `skills/downtrend-duration-analyzer/scripts/generate_histogram_html.py`
