---
layout: default
title: CANSLIM Screener
grand_parent: English
parent: Skill Guides
nav_order: 2
lang_peer: /ja/skills/canslim-screener/
permalink: /en/skills/canslim-screener/
---

# CANSLIM Screener
{: .no_toc }

Screen US stocks using William O'Neil's proven CANSLIM growth stock methodology. Phase 3 implements all 7 components for 100% methodology coverage.
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP Required</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/canslim-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/canslim-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

The CANSLIM Screener applies William O'Neil's growth stock selection system -- developed from studying every major stock winner from 1953 to the present. The methodology identifies 7 common traits that multi-bagger stocks exhibit before their major price advances.

**What it solves:**
- Systematically scores stocks across the 7 CANSLIM dimensions instead of relying on subjective judgment
- Provides composite ratings (0-100) with clear interpretation bands
- Protects against buying in bear markets (M component gates all recommendations)
- Automates the labor-intensive process of analyzing earnings, growth, momentum, institutional activity, and market conditions

**Phase 3 implements all 7 components:**

| Component | Weight | What It Measures |
|-----------|--------|-----------------|
| **C** - Current Earnings | 15% | Quarterly EPS and revenue growth (YoY) |
| **A** - Annual Growth | 20% | 3-year EPS CAGR and stability |
| **N** - Newness | 15% | Distance from 52-week high, breakout detection |
| **S** - Supply/Demand | 15% | Volume-based accumulation/distribution |
| **L** - Leadership | 20% | Multi-period RS (3m/6m/12m vs configurable benchmark, default ^GSPC) |
| **I** - Institutional | 10% | Holder count + ownership % (with Finviz fallback) |
| **M** - Market Direction | 5% | S&P 500 trend vs 50-day EMA |

---

### Evaluation coverage

JSON and Markdown report `evaluation_coverage` over the requested universe before
`--top`. `complete` requires usable evidence for every configured component and
symbol. Ranked rows may retain historical fallback scores; JSON
`evaluation_unavailable` names their unavailable components and reasons. Read
incomplete results as undetermined, even when ranked stocks are displayed.
Measured nonpositive annual EPS remains evaluated. Explicit `--disable-rs`
excludes L from the required set, and supported Finviz ownership recovery counts
as available evidence. L is evaluated only when it was scored against the
benchmark (`rs_scoring_path` `weighted_relative` or `legacy_relative`); the
penalized absolute fallback leaves it unavailable.

For I, a missing or invalid 13F holder count leaves `num_holders` null and I
unavailable. The composite uses a 0-point placeholder. Known ownership and
holder evidence remain visible. A reported zero with an empty holder page is valid.

For N, a valid quote `avgVolume` is preferred. When absent or invalid, reuse S's
90-bar history, exclude its newest potentially unfinished bar and average the
next 50 volumes. This documented reference differs from the provider's average
and adds no API call. All 50 volumes must be finite nonnegative numbers, with a
positive mean. JSON `avg_volume_source` records `quote` or
`history_50_excluding_newest`. Missing current volume or an unusable reference
makes breakout unknown (`null`) and N unavailable; with a usable average, a genuine
zero current volume is a measured non-breakout. The breakout volume ratio must be strictly above 1.4.

For A, unknown revenue in any of four years or a zero starting denominator makes
revenue validation unavailable: revenue CAGR stays `null`, the EPS-only score
has no buyback penalty, and A is marked unavailable in coverage. Measured flat
or ending-zero revenue retains the penalty. Markdown states the missing check;
a high EPS-only score does not establish complete evidence. Rerun affected older
reports to apply these corrections.


## 2. Prerequisites

> An FMP API key is required. Verify your remaining quota and endpoint permissions separately. Access to institutional ownership data may be restricted even when requests remain.
{: .api_required }

**API Requirements:**
- Check the current limits in [FMP plans]({{ '/en/getting-started/' | relative_url }}#fmp-plans).
- Sign up: [https://site.financialmodelingprep.com/developer/docs](https://site.financialmodelingprep.com/developer/docs)

**Python Dependencies:**
- Python 3.7+
- `requests` (FMP API calls)
- `beautifulsoup4` (Finviz web scraping for I component fallback)
- `lxml` (HTML parsing)

```bash
pip install requests beautifulsoup4 lxml
```

### Estimating FMP requests

With an empty cache and distinct symbols, the following estimates assume all requests succeed on the first attempt, including the first 13F quarter.

| Configuration | Estimated requests |
|---|---:|
| 35 stocks, default RS | 3 + 35 × 8 = 283 |
| 40 stocks, default RS | 3 + 40 × 8 = 323 |
| 35 stocks, `--disable-rs` | 3 + 35 × 7 = 248 |
| 35 stocks, `--rs-benchmark QQQ` | 4 + 35 × 8 = 284 |

The screener shares the S&P 500 and VIX quotes and S&P 500 history. A custom RS benchmark adds one history request. Disabling RS skips that extra request and each stock's longer history, setting L to 50.

Older 13F quarters, fallbacks and retries can increase usage. Cache hits and early exits can reduce it. The CLI shows the estimate before screening and counts FMP request attempts at exit. Both reports include these figures (JSON `metadata.fmp_requests`). Attempts include failures and exclude Finviz requests. Check billing in your FMP account and review `evaluation_coverage` for missing data.

---

## 3. Quick Start

```bash
# Set your API key
export FMP_API_KEY=your_key_here

# Run with default S&P 500 universe (top 40 by market cap)
python3 skills/canslim-screener/scripts/screen_canslim.py --output-dir reports/

# Try a smaller universe and check actual usage
python3 skills/canslim-screener/scripts/screen_canslim.py \
  --max-candidates 20 --output-dir reports/
```

Or simply tell Claude:

```
Run a CANSLIM screen on the first 20 stocks in the default universe
```

---

## 4. How It Works

The screener operates in a two-stage pipeline:

**Stage 1 -- Data Collection & Scoring (FMP API + Finviz):**
1. Fetch S&P 500 historical data for M component (market direction) and L component (relative strength benchmark)
2. For each stock, fetch its profile, quote, quarterly and annual statements, 90-bar and 365-bar histories, ownership summary and top holders.
3. Calculate all 7 component scores using dedicated calculator modules
4. When FMP institutional data is incomplete, automatically fall back to Finviz web scraping for ownership percentage

**Stage 2 -- Ranking & Reporting:**
1. Calculate composite weighted score: C(15%) + A(20%) + N(15%) + S(15%) + L(20%) + I(10%) + M(5%)
2. Rank all stocks by composite score (highest first)
3. Generate JSON output for programmatic use and Markdown report for human review

**Finviz fallback behavior:**
- Runs when FMP data cannot establish the ownership percentage
- Scrapes institutional ownership % from Finviz.com (free, no API key needed)
- Rate-limited at 2.0 seconds per request
- If ownership remains unknown, the report flags I as unavailable.

---

## 5. Usage Examples

### Example 1: Default S&P 500 Screening

**Prompt:**
```
Screen the S&P 500 for CANSLIM stocks
```

**What happens:** Claude runs the screener against the default universe of 40 stocks (top S&P 500 by market cap). Takes approximately 2 minutes. Generates a ranked report with composite scores and component breakdowns.

**Why useful:** The quickest way to identify the strongest growth stocks in the large-cap universe using a proven methodology.

---

### Example 2: Semiconductor Sector Focus

**Command:**
```bash
python3 skills/canslim-screener/scripts/screen_canslim.py \
  --universe NVDA AMD QCOM AVGO TXN INTC MU MRVL AMAT LRCX \
  --output-dir reports/
```

**Why useful:** Narrows the analysis to a single high-growth sector. Useful when you already have a sector thesis and want to rank the best candidates within it using CANSLIM criteria.

---

### Example 3: Screening with a limited request budget

**Command:**
```bash
python3 skills/canslim-screener/scripts/screen_canslim.py \
  --max-candidates 20 --top 10 --output-dir reports/
```

With a 250-request allowance, 20 stocks have a first-attempt estimate of 163, leaving room for extra requests. Actual usage can exceed the estimate. `--top 10` limits only the report.

---

### Example 4: Component Deep Dive

After running a screen, examine the component breakdown for a top-scoring stock:

```
Score: 92.3 / 100 (Exceptional+)
  C (Current Earnings): 100/100 - EPS +58% QoQ, Revenue +32%
  A (Annual Growth):     95/100 - 3yr EPS CAGR 42%, consistent growth
  N (Newness):           98/100 - Within 2% of 52-week high, volume breakout
  S (Supply/Demand):     85/100 - Up/Down Volume Ratio 1.65 (Accumulation)
  L (Leadership):        92/100 - 52wk: +45% (+22% vs S&P 500), RS 88
  I (Institutional):     90/100 - 6,199 holders, 68.3% ownership
  M (Market Direction): 100/100 - Strong uptrend, S&P above 50-day EMA
```

**Why useful:** Understanding which components drive the score helps you assess whether the stock's strength is broad-based or concentrated in one area. Stocks with high scores across all components are the most reliable.

---

### Example 5: Bear Market Scenario

When the M component detects a bear market (S&P 500 below 50-day EMA, VIX elevated):

```
Market Condition: BEAR MARKET DETECTED
M Score: 0/100

WARNING: CANSLIM methodology recommends raising 80-100% cash in bear markets.
3 out of 4 stocks follow the market trend. Do NOT initiate new positions.
```

**Why useful:** The M component acts as a circuit breaker. Even if individual stocks score 90+ on other components, CANSLIM's historical data shows that buying in confirmed bear markets has a poor win rate. This protects capital.

---

### Example 6: Interpreting Score Ranges

| Rating | Score | Guidance | Position Sizing |
|--------|-------|----------|----------------|
| Exceptional+ | 90-100 | All components near-perfect. Aggressive buy | 15-20% of portfolio |
| Exceptional | 80-89 | Outstanding fundamentals + momentum. Strong buy | 10-15% of portfolio |
| Strong | 70-79 | Solid across components, minor weaknesses. Standard buy | 8-12% of portfolio |
| Above Average | 60-69 | Meets thresholds with one weak component. Buy on pullback | 5-8% of portfolio |

**Why useful:** The interpretation bands translate abstract scores into concrete position sizing guidance, aligning risk exposure with conviction level.

---

## 6. Understanding the Output

The screener generates two files:
- `canslim_screener_YYYY-MM-DD_HHMMSS.json` -- Structured data for programmatic use
- `canslim_screener_YYYY-MM-DD_HHMMSS.md` -- Human-readable report

**Report sections:**
1. **Market Condition Summary** -- Current trend, M score, and warnings
2. **Top N CANSLIM Candidates** -- Ranked by composite score with:
   - Composite score and rating band
   - Individual component scores with explanatory details
   - Data source notes (e.g., "Institutional data from Finviz")
   - Weakest component identification
3. **Summary Statistics** -- Distribution of ratings (how many Exceptional+, Exceptional, Strong, etc.)
4. **Methodology Note** -- Phase 3: 7 components, 100% coverage

**Quality warnings to watch for:**
- "Revenue declining despite EPS growth" -- Possible buyback distortion
- "Using Finviz institutional ownership data" -- Data source switched (still accurate)
- "Bear market detected" -- M component = 0, do not buy

---

## 7. Tips & Best Practices

- **Always check the M component first.** If M = 0, the rest of the scores are irrelevant from a CANSLIM perspective. Raise cash and wait.
- **Look for broad strength.** A score of 85 with all components above 70 is more reliable than a score of 85 with one component at 100 and another at 40.
- **Check usage after a small run.** Adjust `--max-candidates` according to your remaining quota.
- **Run weekly, not daily.** CANSLIM is a weekly screening methodology. Earnings data updates quarterly, and most components are stable week-to-week.
- **Cross-reference with charts.** CANSLIM identifies fundamentally strong stocks, but entry timing matters. Use the Technical Analyst skill for chart-based entry confirmation.
- **Check ownership coverage.** Review the I component’s data source and quality warning if Finviz was used.

---

## 8. Combining with Other Skills

| Workflow | Steps |
|----------|-------|
| **Full growth stock pipeline** | CANSLIM Screener (rank candidates) > Technical Analyst (confirm chart setup) > Position Sizer (calculate shares) |
| **CANSLIM + VCP** | Run CANSLIM to identify growth leaders, then check if top candidates also show VCP patterns via VCP Screener |
| **Pre-filter with FinViz** | Use FinViz Screener (`fa_epsqoq_o25,ta_sma200_pa,ta_highlow52w_b0to10h`) to build a custom universe, then pass those tickers to CANSLIM Screener with `--universe` |
| **Earnings confirmation** | After CANSLIM ranks candidates, check Earnings Calendar for upcoming report dates to avoid entering before volatile events |
| **Bear market protection** | When CANSLIM M = 0, switch to Market Environment Analysis and Breadth Chart Analyst to monitor for recovery signals |

---

## 9. Troubleshooting

### FMP API rate limit exceeded (429 error)

The script automatically retries after 60 seconds. If the error persists:
- Reduce the universe: `--max-candidates 30`
- Check remaining quota and the reset time for your account
- For higher limits, see [FMP plans]({{ '/en/getting-started/' | relative_url }}#fmp-plans)

### Missing Python libraries

```
ERROR: required libraries not found. Install with: pip install beautifulsoup4 requests lxml
```

Install all dependencies:
```bash
pip install requests beautifulsoup4 lxml
```

### Finviz web scraping failure (403 error)

This occurs when Finviz blocks scraping requests. The script degrades gracefully:
- Falls back to FMP holder count only
- I component score is capped at 70/100 with a 50% penalty
- Wait a few minutes and retry, or verify your network access to finviz.com

### All stocks scoring below 60

This may indicate bear market conditions or a universe lacking growth stocks:
- Check the M component -- if M = 0, follow bear market protocol (raise cash)
- Try a different sector or expand the universe
- In weak markets, scores in the 55-65 range may still be the relative best available

---

## 10. Reference

### CLI Arguments

| Argument | Required | Default | Description |
|----------|----------|---------|-------------|
| `--api-key` | No | `$FMP_API_KEY` | FMP API key |
| `--max-candidates` | No | `40` | Maximum stocks to analyze. Request counts vary. |
| `--top` | No | `20` | Number of top results in the report |
| `--output-dir` | No | `reports/` | Output directory for JSON and Markdown reports |
| `--universe` | No | S&P 500 top 40 | Custom list of ticker symbols |
| `--rs-benchmark` | No | `^GSPC` | Benchmark symbol for L-component RS (e.g. SPY, QQQ, IWM). M component still uses ^GSPC for EMA scale consistency. |
| `--disable-rs` | No | `false` | Skip L component calculation. Saves the per-stock 365-day price fetch and the custom benchmark fetch (when applicable). L is fixed at neutral 50. |
| `--observations-dir` | No | off | Also write one local JSON with the evaluation of every requested symbol, before `--top` |

### Per-Symbol Observations

Add `--observations-dir ./private-observations` to compare the names a report
shows with the ones it leaves out. The run also writes
`canslim_observations_<run_id>.json` (`canslim-observations/v1`), with one row per
distinct requested symbol. Reports and API requests stay the same.

| `status` | Meaning | `reason` |
|---|---|---|
| `ranked` | every configured component was measured | `thresholds_met` or `below_thresholds` |
| `ranked_with_fallback` | ranked, but a component was unavailable | the coverage reason |
| `unavailable` | not ranked | the coverage reason |
| `not_screened` | a requested symbol past `--max-candidates` | `max_candidates` |

- `rank` is the place before `--top`; the report shows ranks up to `display_limit`.
  Equal scores keep the report's order. Rows and `content_sha256` (sorted-key JSON
  of `[config, rows]`) do not depend on `--top`.
- `ranking_score` is what the report ranks by. `composite_score` is the same number
  only when every configured component was measured, and null otherwise.
- An unavailable component of a ranked stock has a null score and its reason in
  `component_reasons`. A row without a rank has only null scores.
  Under `--disable-rs`, L is null with reason `disabled`, and the composite still
  includes the neutral 50.
- `evaluation_coverage` is the report's block. It counts every row except
  `not_screened`, which has its own count.
- `session` is the date of the newest daily bar fetched, or null. `retrieved_at`,
  `observed_at` and `available_at` are UTC times of this run. The provider's
  publication time is unknown, so `provider_published_at` is null. For later
  decisions, use the later of `available_at` and when you received the file.

A run that stops because of RS price gaps writes this file but no reports. A run that
stops at the S&P 500 quote writes neither. If the file cannot be written, the run
prints a warning and keeps the reports. Keep these files local and out of source
control.

### Default Universe

The default universe includes the top 40 S&P 500 stocks by market cap:

```
AAPL, MSFT, GOOGL, AMZN, NVDA, META, TSLA, BRK.B, UNH, JNJ,
XOM, V, PG, JPM, MA, HD, CVX, MRK, ABBV, PEP, COST, AVGO, KO,
ADBE, LLY, TMO, WMT, MCD, CSCO, ACN, ORCL, ABT, NKE, CRM, DHR,
VZ, TXN, AMD, QCOM, INTC
```

### Scoring Formula

```
Composite = C x 0.15 + A x 0.20 + N x 0.15 + S x 0.15 + L x 0.20 + I x 0.10 + M x 0.05
```

### Weighted RS Calculation (Phase 3.1)

The L component now uses a multi-period weighted relative strength against a configurable
benchmark (default `^GSPC`):

```
Weighted RS = 0.40 × rel_3m + 0.30 × rel_6m + 0.30 × rel_12m
```

- Periods: 3m = 63 trading bars, 6m = 126 bars, 12m = 252 bars.
- When some periods are missing (insufficient history), the weights are re-normalized
  over the available periods so they still sum to 1.0.
- **Fallback hierarchy** when full multi-period data is not available:
  1. **No benchmark** → score from the weighted absolute stock performance with a 20% penalty
     (preserves the legacy fallback behavior).
  2. **All multi-period windows missing but >=50 bars of price history available**
     (e.g. fewer than 63 trading bars but a longer-than-50-bar series) → fall back to
     the legacy 365-day full-window absolute return as the scoring input. The 20% penalty
     still applies when no benchmark is present.
  3. **<50 bars of price history** → score=0 with `error` set; no scoring is performed.
- Pass `--rs-benchmark SPY` (or QQQ, IWM, etc.) to swap the benchmark. The M component
  always uses `^GSPC` to keep its EMA calculation in scale.

### Output Schema (Phase 3.1)

The L-component sub-object adds the following fields. Existing fields are preserved for
backward compatibility.

| Field | Type | Description |
|-------|------|-------------|
| `rs_3m_return` / `rs_6m_return` / `rs_12m_return` | float \| null | Stock absolute return over 63 / 126 / 252 trading bars. |
| `benchmark_3m_return` / `benchmark_6m_return` / `benchmark_12m_return` | float \| null | Benchmark absolute return over the same windows. |
| `rel_3m` / `rel_6m` / `rel_12m` | float \| null | Stock minus benchmark (per period). Null when no benchmark. |
| `weighted_stock_performance` | float \| null | Weighted absolute return (used as scoring input when no benchmark). |
| `weighted_relative_performance` | float \| null | Weighted relative return (scoring input when benchmark available). |
| `benchmark_52w_performance` | float \| null | Symbol-neutral successor to `sp500_52w_performance`. |
| `rs_benchmark` | string | Benchmark symbol used (e.g. `^GSPC`, `SPY`). |
| `rs_benchmark_relative_return` | float \| null | Equal to `rel_12m` (252-bar relative). Note: this is **not** the same as legacy `relative_performance`, which uses the full 365-day window. |
| `rs_rating` | string | Short label derived from `rs_rank_percentile`: `Market Leader` / `Strong` / `Above Average` / `Average` / `Laggard` / `Weak`. |
| `rs_component_score` | int | Alias of `score` (0–100). |
| `rs_rank_percentile` | int \| null | **Estimated** percentile derived from relative-performance thresholds. **Not** a cross-sectional percentile within the screened universe. |

Deprecation notes:

- `sp500_52w_performance` is retained for backward compatibility. When `--rs-benchmark`
  is set to a non-`^GSPC` symbol, this field contains that benchmark's return (the field
  name lies). Prefer `benchmark_52w_performance`.
- `relative_performance` continues to mean the 365-day full-window stock − benchmark
  return. It differs from `rs_benchmark_relative_return` (252-bar) and from
  `weighted_relative_performance` (multi-period weighted).

### Rating Bands

| Band | Score | Interpretation |
|------|-------|---------------|
| Exceptional+ | 90-100 | All components near-perfect |
| Exceptional | 80-89 | Outstanding fundamentals + momentum |
| Strong | 70-79 | Solid across components |
| Above Average | 60-69 | Meets thresholds with minor weaknesses |
| Average | 50-59 | Mixed signals |
| Below Average | < 50 | Does not meet CANSLIM criteria |
