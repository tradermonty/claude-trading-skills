---
layout: default
title: "Dividend Growth Pullback Screener"
grand_parent: English
parent: Skill Guides
nav_order: 13
lang_peer: /ja/skills/dividend-growth-pullback-screener/
permalink: /en/skills/dividend-growth-pullback-screener/
---

# Dividend Growth Pullback Screener
{: .no_toc }

Use this skill to find high-quality dividend growth stocks (12%+ annual dividend growth, 1.5%+ yield) that are experiencing temporary pullbacks, identified by RSI oversold conditions (RSI ≤40). This skill combines fundamental dividend analysis with technical timing indicators to identify buying opportunities in strong dividend growers during short-term weakness.
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP Required</span> <span class="badge badge-optional">FINVIZ Optional</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/dividend-growth-pullback-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/dividend-growth-pullback-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

This skill screens for dividend growth stocks that exhibit strong fundamental characteristics but are experiencing temporary technical weakness. It targets stocks with exceptional dividend growth rates (12%+ CAGR) that have pulled back to RSI oversold levels (≤40), creating potential entry opportunities for long-term dividend growth investors.

**Investment Thesis:** High-quality dividend growth stocks (often yielding 1-2.5%) compound wealth through dividend increases rather than high current yield. Buying these stocks during temporary pullbacks (RSI ≤40) can enhance total returns by combining strong fundamental growth with favorable technical entry timing.

---

## 2. When to Use

Use this skill when:
- Looking for dividend growth stocks with exceptional compounding potential (12%+ dividend CAGR)
- Seeking entry opportunities in quality stocks during temporary market weakness
- Willing to accept lower current yields (1.5-3%) for higher dividend growth
- Focusing on total return over 5-10 years rather than current income
- Market conditions show sector rotations or broad pullbacks affecting quality names

**Do NOT use when:**
- Seeking high current income (use value-dividend-screener instead)
- Requiring immediate dividend yields >3%
- Looking for deep value plays with strict P/E or P/B requirements
- Short-term trading focus (<6 months)

---

## 3. Prerequisites

- **FMP API key** required (`FMP_API_KEY` environment variable)
- **FINVIZ Elite** optional (improves performance)
- FMP for analysis; FINVIZ for RSI pre-screening
- Python 3.9+ recommended

---

## 4. Quick Start

```bash
# Two-stage screening with RSI filter (RECOMMENDED)
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py --use-finviz

# FMP-only screening (limited to ~40 stocks due to API limits)
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py --max-candidates 40

# Custom RSI threshold and dividend growth requirements
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py \
  --use-finviz \
  --rsi-max 35 \
  --min-div-growth 15
```

---

## 5. Workflow

### Step 1: Set API Keys

#### Two-Stage Approach (RECOMMENDED)

For optimal performance, use FINVIZ Elite API for pre-screening + FMP API for detailed analysis:

```bash
# Set both API keys as environment variables
export FMP_API_KEY=your_fmp_key_here
export FINVIZ_API_KEY=your_finviz_key_here
```

**Why Two-Stage?**
- **FINVIZ**: Fast pre-screening with RSI filter (1 API call → ~10-50 candidates)
- **FMP**: Detailed fundamental analysis only on pre-screened candidates
- **Result**: Analyze more stocks with fewer FMP API calls (reduces FMP API usage; the stock-screener endpoint used by FMP-only mode is not on the free plan (2026-11) — see [FMP plans]({{ '/en/getting-started/' | relative_url }}#fmp-plans))

#### FMP-Only Approach (Original Method)

If you don't have FINVIZ Elite access:

```bash
export FMP_API_KEY=your_key_here
```

**Limitation**: FMP-only mode needs the stock-screener endpoint, which is not on the free plan (2026-11). Use `--use-finviz` or a plan that includes it (see [FMP plans]({{ '/en/getting-started/' | relative_url }}#fmp-plans)). On a plan that includes the screener, `--max-candidates 40` keeps the request count low.

### Step 2: Execute Screening

**Two-Stage Screening (RECOMMENDED):**

```bash
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py --use-finviz
```

This executes:
1. FINVIZ pre-screen: Dividend yield 0.5-3%, Dividend growth 10%+, EPS growth 5%+, Sales growth 5%+, RSI <40
2. FMP detailed analysis: Verify 12%+ dividend CAGR, calculate exact RSI, analyze fundamentals

**FMP-Only Screening:**

```bash
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py --max-candidates 40
```

**Customization Options:**

```bash
# Two-stage with custom parameters
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py --use-finviz --min-yield 2.0 --min-div-growth 15.0 --rsi-max 35

# FMP-only with custom parameters
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py --min-yield 2.0 --min-div-growth 10.0 --max-candidates 30

# Provide API keys as arguments (instead of environment variables)
python3 skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py --use-finviz --fmp-api-key YOUR_FMP_KEY --finviz-api-key YOUR_FINVIZ_KEY
```

### Step 3: Review Results

The script generates two outputs:

1. **JSON file:** `dividend_growth_pullback_results_YYYY-MM-DD.json`
   - Structured data with all metrics for further analysis
   - Includes dividend growth rates, RSI values, financial health metrics

2. **Markdown report:** `dividend_growth_pullback_screening_YYYY-MM-DD.md`
   - Human-readable analysis with stock profiles
   - Scenario-based probability assessments
   - Entry timing recommendations

### Step 4: Analyze Qualified Stocks

For each qualified stock, the report includes:

**Dividend Growth Profile:**
- Current yield and annual dividend
- 3-year dividend CAGR and consistency
- Payout ratio and sustainability assessment, including FCF status, coverage, basis, and a per-stock explanation.
- Non-REIT sustainability requires earnings payout <80% and reported free cash flow strictly above dividends paid. Negative, zero, insufficient, or missing/invalid FCF cannot confirm sustainability; metrics fallback is display-only.
- Only explicit REIT flags or REIT industries use simplified FFO payout <80%. Real Estate sector alone does not identify a REIT. Simplified FFO requires net income and depreciation/amortization and excludes property-sale adjustments. FCF status is informational for identified REITs.
- Decisions use unrounded values. Coverage shortfalls do not establish a certain future dividend cut.

**Technical Timing:**
- Current RSI value (≤40 = oversold)
- RSI context (extreme oversold <30 vs. early pullback 30-40)
- Price action relative to recent trend

**Quality Metrics:**
- Revenue and EPS growth (confirms business momentum)
- Financial health (debt levels, liquidity ratios)
- Profitability (ROE, profit margins)

**Investment Recommendation:**
- Entry timing assessment (immediate vs. wait for confirmation)
- Risk factors specific to the stock
- Upside scenarios based on dividend growth compounding

---

## 6. Resources

**References:**

- `skills/dividend-growth-pullback-screener/references/dividend_growth_compounding.md`
- `skills/dividend-growth-pullback-screener/references/fmp_api_guide.md`
- `skills/dividend-growth-pullback-screener/references/rsi_oversold_strategy.md`

**Scripts:**

- `skills/dividend-growth-pullback-screener/scripts/screen_dividend_growth_rsi.py`

## Regular dividend eligibility and annual basis

Exclude explicitly special, supplemental, one-time and extra payments identified by label/frequency; do not infer specials from a large ordinary raise. Ignore future ex-dates before consuming amounts. Missing, boolean, nonnumeric, non-finite or non-positive eligible regular amounts make the analysis unavailable rather than silently becoming zero. Provider completeness, split/FX adjustment and unlabelled special detection are not certified here.

Use the latest four consecutive available completed calendar years for the three-year CAGR and annual yield numerator. Exclude every year at or after the evaluation year, including future declarations; do not compress missing years into a three-year interval or a continuous growth streak. Current-year partial cash is not an annual total. An optional Python `as_of` date makes historical tests deterministic; the CLI keeps its current-date behavior. The latest available year is not proof of freshness or complete provider history.

Read `annual_dividend_basis` in result rows and JSON metadata (`regular_completed_calendar_year`). The Markdown report explains the completed-calendar-year basis.


### Missing evidence and empty results

Missing/null or invalid eligible dividend payments are missing evidence, not a measured CAGR rejection. An empty dividend history (`missing_data`) or fewer than four consecutive completed dividend years (`insufficient_history`) is also unresolved, so a zero-result run containing such a symbol exits 1 with `incomplete_evaluation`. This is not a provider failure: the screener cannot tell a non-payer from a missing response. FMP-only mode has no dividend pre-filter, so such runs usually report partial coverage; `--use-finviz` pre-filters on yield and dividend growth. With `--min-div-growth 0`, a 0.0% CAGR passes the dividend gate. Unavailable leverage or current-ratio evidence alone remains unresolved and is not counted in `health_excluded`; a measured health failure still rejects the stock. An empty run with an unresolved candidate emits `ZERO_RESULT_REASON=incomplete_evaluation` to stderr and exits 1. Fully measured rejections exit 0. Non-empty rankings keep their existing ordering.

### Evaluation coverage

JSON reports `evaluation_coverage` at the top level over the requested symbols (the FINVIZ symbols,
or the FMP screener candidates after `--max-candidates`). A symbol is evaluated when a threshold
rejected it on usable data, or when it qualified with measured revenue and EPS growth and usable
ROE, net profit margin, P/E and P/B. Growth uses the first four annual statements. A malformed
row cannot be replaced by an older year. Other symbols count once under `rate_limited`,
`plan_gated`, `provider_error`, `missing_data`, `invalid_data`, `insufficient_history` or
`analysis_failed`. Qualified rows keep their ranking rules. Their JSON `evaluation_unavailable`
and Markdown notes flag missing growth or key metrics. If both are missing, the summary counts
the growth reason. Markdown and the console print evaluated / total, and an incomplete
empty report says the result is undetermined.
