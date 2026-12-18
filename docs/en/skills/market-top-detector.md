---
layout: default
title: "Market Top Detector"
grand_parent: English
parent: Skill Guides
nav_order: 31
lang_peer: /ja/skills/market-top-detector/
permalink: /en/skills/market-top-detector/
---

# Market Top Detector
{: .no_toc }

Assesses heuristic market top risk using O'Neil Distribution Days, Minervini Leading Stock Deterioration, and Monty Defensive Sector Rotation. Generates a 0-100 composite score with risk zone classification. Use when user asks about market top risk, distribution days, defensive rotation, leadership breakdown, or whether to reduce equity exposure. Focuses on 2-8 week tactical timing signals for 10-20% corrections.
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP Required</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/market-top-detector.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/market-top-detector){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

The 0-100 score is a heuristic risk score, not an estimated event probability. Risk budgets are policy heuristics. Historical vectors are retrospective illustrations. Missing evidence or weighted RMS distance above 15 yields no comparable episode. No measured point-in-time calibration results are supplied.

[Point-in-time evaluation protocol](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/market-top-detector/references/point_in_time_evaluation.md)

# Market Top Detector Skill

---

## 2. When to Use

**English:**
- User asks "Is the market topping?" or "Are we near a top?"
- User notices distribution days accumulating
- User observes defensive sectors outperforming growth
- User sees leading stocks breaking down while indices hold
- User asks about reducing equity exposure timing
- User wants to assess correction risk for the next 2-8 weeks


---

## 3. Prerequisites

- **API Key:** FMP required; set `FMP_API_KEY` or pass `--api-key`. TraderMonty breadth CSV data is public and does not replace FMP index, ETF and stock data.
- **Python 3.9+** recommended

---

## 4. Quick Start

For a live run, omit `--as-of` to use today's date in `America/New_York`. The following Bash command supplies the same date explicitly as `YYYY-MM-DD` and uses `FMP_API_KEY` from the environment.

<!-- exec: api -->
```bash
python3 skills/market-top-detector/scripts/market_top_detector.py \
  --as-of "$(TZ=America/New_York date +%Y-%m-%d)" --output-dir reports/
```

Only today's New York date is valid, even on weekends. A past or future date, a timestamp or a malformed date causes exit code 2 before the live fetch. The provider supplies current quotes, so replaying a past date would require a separate archive of quotes available at that time.

This minimal example omits the manual inputs. For the full assessment in Phase 2, collect the required 50-day breadth and put/call readings below, including their observation dates.

```bash
1. S&P 500 Breadth (200DMA above %)
   AUTO-FETCHED from TraderMonty CSV (no WebSearch needed)
   The script fetches this automatically from GitHub Pages CSV data.
   Override: --breadth-200dma [VALUE] to use a manual value instead.
   Disable: --no-auto-breadth to skip auto-fetch entirely.

2. [REQUIRED] S&P 500 Breadth (50DMA above %)
   Valid range: 20-100
   Primary search: "S&P 500 percent stocks above 50 day moving average"
   Fallback: "market breadth 50dma site:barchart.com"
   Record the data date

3. [REQUIRED] CBOE Equity Put/Call Ratio
   Valid range: 0.30-1.50
   Primary search: "CBOE equity put call ratio today"
   Fallback: "CBOE total put call ratio current"
   Fallback: "put call ratio site:cboe.com"
   Record the data date

4. [OPTIONAL] VIX Term Structure
   Values: steep_contango / contango / flat / backwardation
   Primary search: "VIX VIX3M ratio term structure today"
   Fallback: "VIX futures term structure contango backwardation"
   Note: Auto-detected from FMP API if VIX3M quote available.
   CLI --vix-term overrides auto-detection.

5. [OPTIONAL] Margin Debt YoY %
   Primary search: "FINRA margin debt latest year over year percent"
   Fallback: "NYSE margin debt monthly"
   Note: Typically 1-2 months lagged. Record the reporting month.
```

---

## 5. Workflow

### Phase 1: Data Collection via WebSearch

Before running the Python script, collect the following data using WebSearch.
**Data Freshness Requirement:** All data must be from the most recent 3 business days. Stale data degrades analysis quality.

```
1. S&P 500 Breadth (200DMA above %)
   AUTO-FETCHED from TraderMonty CSV (no WebSearch needed)
   The script fetches this automatically from GitHub Pages CSV data.
   Override: --breadth-200dma [VALUE] to use a manual value instead.
   Disable: --no-auto-breadth to skip auto-fetch entirely.

2. [REQUIRED] S&P 500 Breadth (50DMA above %)
   Valid range: 20-100
   Primary search: "S&P 500 percent stocks above 50 day moving average"
   Fallback: "market breadth 50dma site:barchart.com"
   Record the data date

3. [REQUIRED] CBOE Equity Put/Call Ratio
   Valid range: 0.30-1.50
   Primary search: "CBOE equity put call ratio today"
   Fallback: "CBOE total put call ratio current"
   Fallback: "put call ratio site:cboe.com"
   Record the data date

4. [OPTIONAL] VIX Term Structure
   Values: steep_contango / contango / flat / backwardation
   Primary search: "VIX VIX3M ratio term structure today"
   Fallback: "VIX futures term structure contango backwardation"
   Note: Auto-detected from FMP API if VIX3M quote available.
   CLI --vix-term overrides auto-detection.

5. [OPTIONAL] Margin Debt YoY %
   Primary search: "FINRA margin debt latest year over year percent"
   Fallback: "NYSE margin debt monthly"
   Note: Typically 1-2 months lagged. Record the reporting month.
```

### Phase 2: Execute Python Script

Run the script with collected data as CLI arguments:

```bash
python3 skills/market-top-detector/scripts/market_top_detector.py \
  --api-key $FMP_API_KEY \
  --breadth-50dma [VALUE] --breadth-50dma-date [YYYY-MM-DD] \
  --put-call [VALUE] --put-call-date [YYYY-MM-DD] \
  --vix-term [steep_contango|contango|flat|backwardation] \
  --margin-debt-yoy [VALUE] --margin-debt-date [YYYY-MM-DD] \
  --output-dir reports/ \
  --context "Consumer Confidence=[VALUE]" "Gold Price=[VALUE]"
# 200DMA breadth is auto-fetched from TraderMonty CSV.
# Override with --breadth-200dma [VALUE] if needed.
# Disable with --no-auto-breadth to skip auto-fetch.
```

The script will:
1. Fetch quotes and history for the S&P 500 and QQQ, plus VIX and (unless `--vix-term` is set) VIX3M quotes
2. Check 20 ETF quotes and fetch history for up to 10 leaders, or use 8 fixed ETFs with `--static-basket`
3. Fetch Sector ETF (XLU, XLP, XLV, VNQ, XLK, XLC, XLY) data
4. Calculate all 6 components
5. Generate composite score and reports

### Phase 3: Present Results

Present the generated Markdown report to the user, highlighting:
- Composite score and risk zone
- Data freshness warnings (if any data older than 3 days)
- Strongest warning signal (highest component score)
- Historical comparison (closest past top pattern)
- What-if scenarios (sensitivity to key changes)
- Recommended actions based on risk zone
- Follow-Through Day status (if applicable)
- Delta vs previous run (if prior report exists)

---

---

## 6. Resources

**References:**

- `skills/market-top-detector/references/distribution_day_guide.md`
- `skills/market-top-detector/references/historical_tops.md`
- `skills/market-top-detector/references/market_top_methodology.md`

**Scripts:**

- `skills/market-top-detector/scripts/breadth_csv_client.py`
- `skills/market-top-detector/scripts/fmp_client.py`
- `skills/market-top-detector/scripts/historical_comparator.py`
- `skills/market-top-detector/scripts/market_top_detector.py`
- `skills/market-top-detector/scripts/report_generator.py`
- `skills/market-top-detector/scripts/scenario_engine.py`
- `skills/market-top-detector/scripts/scorer.py`
- `skills/market-top-detector/scripts/utils.py`

## Missing price bars

A missing or invalid field in a used price window makes the component unavailable
with dated `data_gaps` diagnostics. Zero volume is valid; zero prices are not.
Existing missing-key fallbacks remain, but invalid primary values cannot be
rescued by another field. No bars are dropped or replaced with zero. Markdown
shows N/A and unavailable components contribute no weight. If every component
is unavailable, the JSON score is null, zone is Unavailable, and risk budget is
Not assessed. Exposure Coach treats this as missing input; the strategy
synthesizer stops before producing allocations. This is missing-data handling,
not a change to the valid-data risk scoring formula or policy calibration.
