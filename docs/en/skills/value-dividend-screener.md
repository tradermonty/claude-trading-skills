---
layout: default
title: "Value Dividend Screener"
grand_parent: English
parent: Skill Guides
nav_order: 44
lang_peer: /ja/skills/value-dividend-screener/
permalink: /en/skills/value-dividend-screener/
---

# Value Dividend Screener
{: .no_toc }

Screen US stocks for high-quality dividend opportunities combining value characteristics (P/E ratio under 20, P/B ratio under 2), attractive yields (3% or higher), and consistent growth (dividend/revenue/EPS trending up over 3 years). Supports two-stage screening using FINVIZ Elite API for efficient pre-filtering followed by FMP API for detailed analysis. Use when user requests dividend stock screening, income portfolio ideas, or quality value stocks with strong fundamentals.
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">FINVIZ Optional</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/value-dividend-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/value-dividend-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

This skill identifies high-quality dividend stocks that combine value characteristics, attractive income generation, and consistent growth using a **two-stage screening approach**:

1. **FINVIZ Elite API (Optional but Recommended)**: Pre-screen stocks with basic criteria (fast, cost-effective)
2. **Financial Modeling Prep (FMP) API**: Detailed fundamental analysis of candidates

Screen US equities based on quantitative criteria including valuation ratios, dividend metrics, financial health, and profitability. Generate comprehensive reports ranking stocks by composite quality scores with detailed fundamental analysis.

FMP-only screening requires `company-screener` access. `--use-finviz` replaces this step with FINVIZ Elite but still needs FMP quotes, profiles, ratios, financial statements, dividends and daily prices. See [FMP plans]({{ '/en/getting-started/' | relative_url }}#fmp-plans).

---

**Price-history quality:** RSI screening needs at least 20 returned closing-price
observations, all numeric, finite and positive. Missing or invalid closes cause
the candidate to be skipped with an `RSI unavailable` diagnostic; processing of
valid candidates continues. The full chronology and raw-close price basis stay
intact. A skipped candidate is unevaluated, rather than an oversold-test result.

## 2. When to Use

Invoke this skill when the user requests:
- "Find high-quality dividend stocks"
- "Screen for value dividend opportunities"
- "Show me stocks with strong dividend growth"
- "Find income stocks trading at reasonable valuations"
- "Screen for sustainable high-yield stocks"
- Any request combining dividend yield, valuation metrics, and fundamental analysis

---

## 3. Prerequisites

- **FMP API key** required (`FMP_API_KEY` environment variable)
- **FINVIZ Elite** required only with `--use-finviz`
- FMP usage depends on the number of candidates that pass the initial screen.
- Python 3.9+ recommended

---

## 4. Quick Start

```bash
# Two-stage screening (FINVIZ Elite prescreen)
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz

# FMP-only screening (no FINVIZ required)
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py

# Custom parameters
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py \
  --use-finviz \
  --top 50 \
  --output custom_results.json
```

---

## 5. Workflow

### Step 1: Verify API Key Availability

**For Two-Stage Screening (Recommended):**

Check if both API keys are available:

```python
import os
fmp_api_key = os.environ.get('FMP_API_KEY')
finviz_api_key = os.environ.get('FINVIZ_API_KEY')
```

If not available, ask user to provide API keys or set environment variables:
```bash
export FMP_API_KEY=your_fmp_key_here
export FINVIZ_API_KEY=your_finviz_key_here
```

**For FMP-Only Screening:**

Check if FMP API key is available:

```python
import os
api_key = os.environ.get('FMP_API_KEY')
```

If not available, ask user to provide API key or set environment variable:
```bash
export FMP_API_KEY=your_key_here
```

**FINVIZ Elite API Key:**
- Requires FINVIZ Elite subscription
- Provides access to CSV export of pre-screened results
- Can reduce FMP usage if the prescreen narrows the candidate list

Provide instructions from `references/fmp_api_guide.md` if needed.

### Step 2: Execute Screening Script

Run the screening script with appropriate parameters:

By default, results are saved to `reports/dividend_screener_results.json` under
the current working directory. Use `--output` to choose a different path.

#### **Two-Stage Screening (RECOMMENDED)**

Uses FINVIZ for pre-screening, then FMP for detailed analysis:

**Default execution (Top 20 stocks):**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz
```

**With explicit API keys:**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz \
  --fmp-api-key $FMP_API_KEY \
  --finviz-api-key $FINVIZ_API_KEY
```

**Custom top N:**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz --top 50
```

**Custom output location:**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --use-finviz --output /path/to/results.json
```

**Script behavior (Two-Stage):**
1. FINVIZ Elite pre-screening:
   - Market cap: Mid-cap or higher
   - Dividend yield: 3%+
   - Dividend growth (3Y): 5%+
   - EPS growth (3Y): Positive
   - P/B: Under 2
   - P/E: Under 20
   - Sales growth (3Y): Positive
   - Geography: USA
2. FMP detailed analysis of FINVIZ results (typically 20-50 stocks):
   - Dividend growth rate calculation (3-year CAGR)
   - Revenue and EPS trend analysis
   - Dividend sustainability assessment (payout ratios, FCF coverage)
   - Financial health metrics (debt-to-equity, current ratio)
   - Quality scoring (ROE, profit margins)
3. Composite scoring and ranking
4. Output top N stocks to JSON file

**Expected runtime (Two-Stage):** 2-3 minutes for 30-50 FINVIZ candidates (much faster than FMP-only)

#### **FMP-Only Screening (Original Method)**

FMP supplies both the initial screen and the detailed analysis.

**Default execution:**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py
```

**With explicit API key:**
```bash
python3 skills/value-dividend-screener/scripts/screen_dividend_stocks.py --fmp-api-key $FMP_API_KEY
```

**Script behavior (FMP-Only):**
1. Filter `company-screener` results for dividend yield >=3.0%, then check P/E <=20 and P/B <=2 using `ratios`.
2. Detailed analysis of candidates (typically 100-300 stocks):
   - Same detailed analysis as two-stage approach
3. Composite scoring and ranking
4. Output top N stocks to JSON file

**Expected runtime (FMP-Only):** 5-15 minutes for 100-300 candidates (rate limiting applies)

**API Usage Comparison:**
- Two-stage screening requests an FMP quote, profile and ratios for each FINVIZ candidate.
- FMP-only screening requests `company-screener` once, then `ratios` per candidate up to `--max-candidates`.
- In either mode, budget six more calls per detailed analysis (three statements, key metrics, dividends and daily prices), plus any profile lookups or retries.

### Step 3: Parse and Analyze Results

Read the generated JSON file:

```python
import json

with open('reports/dividend_screener_results.json', 'r') as f:
    data = json.load(f)

metadata = data['metadata']
stocks = data['stocks']
```

**Key data points per stock:**
- Basic info: `symbol`, `company_name`, `sector`, `market_cap`, `price`
- Valuation: `dividend_yield`, `pe_ratio`, `pb_ratio`
- Growth metrics: `dividend_cagr_3y`, `revenue_cagr_3y`, `eps_cagr_3y`
- Sustainability: `payout_ratio`, `fcf_payout_ratio`, `fcf_amount`, `fcf_status`, `fcf_coverage_status`, `sustainability_basis`, `dividend_sustainable`, `sustainability_bonus`, `sustainability_note`
- Financial health: `debt_to_equity`, `current_ratio`, `financially_healthy`
- Quality: `roe`, `profit_margin`, `quality_score`
- Overall ranking: `composite_score`

For non-REITs, the 10-point sustainability bonus requires an earnings payout below 80% and observed FCF strictly above dividends. `fcf_status` distinguishes positive, zero, negative, and missing FCF; `fcf_coverage_status` additionally distinguishes an insufficient positive FCF, exact coverage without a buffer (`AT_LIMIT`), missing dividend data, and no dividend. A negative or zero FCF is an observed shortfall, not a prediction of a dividend cut. For a confirmed REIT, `sustainability_basis: FFO` identifies the sector-specific test; the FCF observation remains visible but is not a veto. Include `sustainability_note` and both statuses in the human report, especially when data is missing.

### Step 4: Generate Markdown Report

Create structured markdown report for user with following sections:

#### Report Structure

```markdown
# Value Dividend Stock Screening Report

**Generated:** [Timestamp]
**Screening Criteria:**
- Dividend Yield: >= 3.5%
- P/E Ratio: <= 20
- P/B Ratio: <= 2
- Dividend Growth (3Y CAGR): >= 5%
- Revenue Trend: Positive over 3 years
- EPS Trend: Positive over 3 years

**Total Results:** [N] stocks

---

---

## 6. Resources

**References:**

- `skills/value-dividend-screener/references/fmp_api_guide.md`
- `skills/value-dividend-screener/references/screening_methodology.md`

**Scripts:**

- `skills/value-dividend-screener/scripts/screen_dividend_stocks.py`

## Regular dividend eligibility and annual basis

Exclude explicitly special, supplemental, one-time and extra payments identified by label/frequency; do not infer specials from a large ordinary raise. Ignore future ex-dates before consuming amounts. Missing, boolean, nonnumeric, non-finite or non-positive eligible regular amounts make the analysis unavailable rather than silently becoming zero. Provider completeness, split/FX adjustment and unlabelled special detection are not certified here.

For growth and the yield numerator, group the latest N regular payments at a stable supported cadence (12 monthly, 4 quarterly, 2 semiannual or 1 annual) into equal payment-year buckets. Require enough full buckets for the requested CAGR. Infer cadence only from ex-date intervals, within distinct +/-20% median-gap bands; per-row provider `frequency` labels never veto an interval-supported cadence because they are inconsistent (a normal quarterly payment can be tagged `Irregular`). Require individual gaps within 0.5..1.5 nominal intervals and matched payments N places apart within 365.25 +/-31 days. For semiannual payers only, allow a matched-year spacing outside that band when the selected window covers exactly the requested consecutive calendar years with exactly two regular payments per year across the supplied history, and every selected row explicitly identifies a semiannual frequency. Keep the individual-gap and freshness checks; absent or conflicting frequency evidence does not qualify for this exception. Reject unsupported cadences, duplicate regular dates, missing-payment gaps and stale last payments (one interval plus min(31 days, half an interval)). If that check fails and recent rows contain `Irregular`-labelled payments, retry once without them (treated as supplementals) and report `dividend_supplementals_excluded`; if the retry also fails the analysis stays unavailable. This retains current ordinary raises without fixed 365-day boundary artifacts. These supported bounds are not proof of data completeness. The separate stability score uses regular cash in available completed calendar years, with streaks broken at year gaps.

Read `annual_dividend_basis` in result rows and JSON metadata (`regular_payment_year`). The value CLI also prints the basis; this is a latest regular-payment year, not a literal fixed-day TTM or a forward dividend.


### Missing evidence and empty results

Missing/null or invalid eligible dividend payments are missing evidence, not a measured CAGR rejection. A valid empty dividend history remains a rejection. The value screener also treats missing/invalid annual-dividend fields and any of the four required revenue observations as unresolved; reported numeric zero remains measured. An empty run with an unresolved candidate emits `ZERO_RESULT_REASON=incomplete_evaluation` to stderr and exits 1. Fully measured rejections exit 0. Non-empty rankings keep their existing ordering.
