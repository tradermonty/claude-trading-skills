---
name: value-dividend-screener
description: Screen US stocks for high-quality dividend opportunities combining value characteristics (P/E ratio under 20, P/B ratio under 2), attractive yields (3% or higher), and consistent growth (dividend/revenue/EPS trending up over 3 years). Supports two-stage screening using FINVIZ Elite API for efficient pre-filtering followed by FMP API for detailed analysis. Use when user requests dividend stock screening, income portfolio ideas, or quality value stocks with strong fundamentals.
---

# Value Dividend Screener

## Overview

This skill identifies high-quality dividend stocks that combine value characteristics, attractive income generation, and consistent growth using a **two-stage screening approach**:

1. **FINVIZ Elite API (Optional but Recommended)**: Pre-screen stocks with basic criteria (fast, cost-effective)
2. **Financial Modeling Prep (FMP) API**: Detailed fundamental analysis of candidates

Screen US equities based on quantitative criteria including valuation ratios, dividend metrics, financial health, and profitability. Generate comprehensive reports ranking stocks by composite quality scores with detailed fundamental analysis.

FMP-only screening requires `company-screener` access. `--use-finviz` replaces this step with FINVIZ Elite but still needs FMP quotes, profiles, ratios, financial statements, dividends and daily prices. See `docs/en/getting-started.md#fmp-plans`.

## When to Use

Invoke this skill when the user requests:
- "Find high-quality dividend stocks"
- "Screen for value dividend opportunities"
- "Show me stocks with strong dividend growth"
- "Find income stocks trading at reasonable valuations"
- "Screen for sustainable high-yield stocks"
- Any request combining dividend yield, valuation metrics, and fundamental analysis

## Prerequisites

- **FMP API key:** Required for both modes. Set `FMP_API_KEY` or pass `--fmp-api-key`.
- **FINVIZ Elite API key:** Required for `--use-finviz` only. Set `FINVIZ_API_KEY` or pass `--finviz-api-key`.
- **Python:** 3.9+ with `requests>=2.31.0` (see `requirements.txt`).

## Price-history quality

RSI screening needs at least 20 returned closing-price observations. Every close
in that history must be numeric, finite and positive. A candidate with missing
or invalid closes is skipped with `RSI unavailable` on stderr; valid candidates
continue. The full chronology and raw-close price basis are preserved. This
exclusion means the candidate could not be evaluated, not that it passed or
failed the oversold test.

## Workflow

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
python3 scripts/screen_dividend_stocks.py --use-finviz
```

**With explicit API keys:**
```bash
python3 scripts/screen_dividend_stocks.py --use-finviz \
  --fmp-api-key $FMP_API_KEY \
  --finviz-api-key $FINVIZ_API_KEY
```

**Custom top N:**
```bash
python3 scripts/screen_dividend_stocks.py --use-finviz --top 50
```

**Custom output location:**
```bash
python3 scripts/screen_dividend_stocks.py --use-finviz --output /path/to/results.json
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
python3 scripts/screen_dividend_stocks.py
```

**With explicit API key:**
```bash
python3 scripts/screen_dividend_stocks.py --fmp-api-key $FMP_API_KEY
```

**Script behavior (FMP-Only):**
1. Filter `company-screener` results for dividend yield >=3.0%, then check P/E <=20 and P/B <=2 using `ratios`.
2. Detailed analysis of candidates (typically 100-300 stocks):
   - Same detailed analysis as two-stage approach
3. Composite scoring and ranking
4. Output top N stocks to JSON file

**Expected runtime (FMP-Only):** 5-15 minutes for 100-300 candidates (rate limiting applies)

**API Usage Comparison:**
- Two-stage screening requests an FMP quote for each FINVIZ candidate. A missing or mismatched quote symbol counts as `invalid_data` for the requested ticker. Only matching quotes proceed to profile and ratios lookups and ranking.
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
coverage = data.get('evaluation_coverage')
```

When `evaluation_coverage` is present, show its `evaluated / universe_size`
and `verdict` beside the result count, followed by `not_evaluated_reasons`.
The universe contains unique named FMP company-screener symbols before the
yield/valuation gates and candidate cap (excluding ETFs/funds), or every
requested FINVIZ pre-screen symbol before enrichment. `--top` and the RSI
output preference do not reduce that universe. A measured rejection counts
as evaluated; missing required evidence does not.

Keep ranked rows and their scores when `evaluation_unavailable` names input
gaps. Show each component and reason, and explain that the row retains fallback
scores and was not fully evaluated. Finite P/E and P/B observations are required
for complete coverage in both screening modes; a FINVIZ pre-screen alone does
not establish the ratios reported by FMP. Coverage does not certify provider
accuracy, freshness or future performance.

For zero results with `partial` or `not_evaluable` coverage, say **undetermined**,
not that no opportunities exist. Existing empty-result, plan and credential
exits still produce no JSON report; use the current run's console diagnostics
instead. An existing file at `--output` may belong to an earlier run. Short
income history or clean empty dividend history can retain a legacy exit code
of zero while coverage is unavailable: exit success does not mean complete
evaluation.

Legacy JSON without the block remains readable. Label its coverage **not
reported / unknown**; never derive evaluated counts, reasons or a complete
verdict from the number of stocks, a score or the exit code.

**Key data points per stock:**
- Basic info: `symbol`, `company_name`, `sector`, `market_cap`, `price`
- Valuation: `dividend_yield`, `pe_ratio`, `pb_ratio`
- Growth metrics: `dividend_cagr_3y`, `revenue_cagr_3y`, `eps_cagr_3y`
- Sustainability: `payout_ratio`, `fcf_payout_ratio`, `fcf_amount`, `fcf_status`, `fcf_coverage_status`, `sustainability_basis`, `dividend_sustainable`, `sustainability_bonus`, `sustainability_note`
- Financial health: `debt_to_equity`, `current_ratio`, `financially_healthy`
- Quality: `roe`, `profit_margin`, `quality_score`
- Overall ranking: `composite_score`
- Input gaps: `evaluation_unavailable` (component-to-reason mapping; additive)

### Step 4: Generate Markdown Report

Create structured markdown report for user with following sections:

#### Report Structure

Read `references/report_template.md` for the full markdown report template.

Carry the supplied coverage counts/verdict beside **Total Results**, list
unavailable reasons and qualify partial rankings. If no block was supplied,
use the template's **not reported / unknown** wording without inventing counts.
An incomplete zero-result conclusion is **undetermined**, including when the
legacy CLI returned zero without writing a report. Generate Markdown in this
step; the screening CLI itself writes JSON only.

In the human report, keep observed FCF and dividend coverage separate. Negative FCF means an observed shortfall; zero FCF means no cash coverage; `MISSING_DATA` means the source fields were unavailable. None proves a future dividend cut. `AT_LIMIT` means FCF equals dividends with no buffer and earns no bonus. For confirmed REITs, use FFO as the decision basis and show FCF status as context even when it is negative; do not apply FFO treatment to a company solely because its sector is Real Estate. Copy `sustainability_note` into the explanation rather than replacing an unknown status with a sustainability claim.

### Step 5: Provide Context and Methodology

Reference screening methodology when explaining results:

**Key concepts to explain:**
- Why these specific thresholds (3.5% yield, P/E 20, P/B 2)
- Importance of dividend growth vs. static high yield
- How composite score balances value, growth, and quality
- Dividend sustainability vs. dividend trap distinction
- Financial health metrics significance

Load `references/screening_methodology.md` to provide detailed explanations of:
- Phase 1: Initial quantitative filters
- Phase 2: Growth quality filters
- Phase 3: Sustainability and quality analysis
- Composite scoring system
- Investment philosophy and limitations

### Step 6: Answer Follow-up Questions

Read `references/follow_up_questions.md` for answers to common follow-up questions.

## Resources

Read `references/resource_descriptions.md` for the description of the screening script and of each reference file.

## Advanced Usage

Read `references/advanced_usage.md` to customize criteria, screen a sector, exclude REITs and financials or export CSV.

## Troubleshooting

### "ERROR: requests library not found"
The script prints this error to stderr and exits with status 2. The message includes the full path of this skill's `requirements.txt`, so the hint works from any directory.

**Solution:** Install the skill's dependencies
```bash
pip install -r skills/value-dividend-screener/requirements.txt
```

### "ERROR: FMP API key required"
**Solution:** Set environment variable or provide via command-line
```bash
export FMP_API_KEY=your_key_here
# OR
python3 scripts/screen_dividend_stocks.py --fmp-api-key your_key_here
```

### "ERROR: FINVIZ API key required when using --use-finviz"
**Solution:** Set environment variable or provide via command-line
```bash
export FINVIZ_API_KEY=your_key_here
# OR
python3 scripts/screen_dividend_stocks.py --use-finviz --finviz-api-key your_key_here
```

**Note:** FINVIZ Elite subscription required

### "ERROR: FINVIZ API authentication failed"
**Possible causes:**
1. Invalid FINVIZ API key
2. FINVIZ Elite subscription expired
3. API key format incorrect

**Solution:**
- Verify FINVIZ Elite subscription is active
- Check API key for typos (should be alphanumeric string)
- Log into FINVIZ Elite account and verify API key in settings
- Try accessing FINVIZ Elite screener manually to confirm subscription

### "ERROR: FINVIZ pre-screening failed or returned no results"
**Possible causes:**
1. FINVIZ API connection issue
2. Screening criteria too restrictive (no stocks match)
3. Market conditions (bear market may yield fewer results)

**Solution:**
- Check internet connection
- Verify FINVIZ Elite website is accessible
- Try FMP-only method as fallback:
  ```bash
  python3 scripts/screen_dividend_stocks.py
  ```

### "WARNING: Rate limit exceeded"
**Solution:** Script automatically retries after 60 seconds. If persistent:
- Check the provider’s reset time before retrying.
- In FMP-only mode, lower `--max-candidates` to reduce ratios requests.
- Check your plan’s request budget and endpoint access.

### "No stocks found matching all criteria"
**Solution:** Criteria may be too restrictive
- Relax P/E threshold (increase from 20)
- Lower dividend yield requirement (decrease from 3.5%)
- Reduce dividend growth requirement (decrease from 5%)
- Check market conditions (bear markets may have fewer qualifiers)

A run with no stocks prints one `ZERO_RESULT_REASON=<code>` line to stderr. Exit 0 with
`all_candidates_rejected` means every candidate was evaluated and rejected by the criteria (a quiet
day; no output file is written). Exit 1 means a data failure ended the run empty:
`universe_fetch_failed`, `universe_empty`, `universe_missing_required_field:<symbol|price|lastAnnualDividend>`
(FMP-only mode) or `incomplete_evaluation` (some candidate never reached an explicit threshold
rejection: a failed, empty or wrongly shaped response, an empty or short dividend
history, a non-finite CAGR, a rate limit, or a FINVIZ symbol without a usable quote). A plan-restricted endpoint exits 1 with the
code of the stage that failed. The FINVIZ pre-screen failure keeps its existing ERROR and exit 1.
See `docs/dev/provider-contracts.md`.

### Script runs slowly
**Expected behavior:** Script includes 0.3s delay between API calls for rate limiting
- 100 stocks analyzed = ~8-10 minutes
- First 20-30 qualifying stocks usually found within first 50-70 analyzed

## Performance & Cost Optimization

Read `references/performance_and_cost.md` for API call comparison and cost analysis.

## Version History

- **v1.1** (November 2025): Added FINVIZ Elite integration for two-stage screening
- **v1.0** (November 2025): Initial release with comprehensive multi-phase screening


## Shared FMP client

FMP data access uses the bundled generated `scripts/fmp_client.py`. Existing CLI
key/environment precedence, financial calculations and successful output shapes
are preserved. The migrated paths use stable endpoints only; a denied or failed
stable request does not fall back to retired v3 URLs. The shared client masks raw
and URL-encoded key echoes, retries malformed JSON once, and retries a 429 once
with a 60-second wait before stopping on a repeated rate limit. FINVIZ, where
used, remains a separate client.

## Regular dividend eligibility and annual basis

Exclude explicitly special, supplemental, one-time and extra payments identified by label/frequency; do not infer specials from a large ordinary raise. Ignore future ex-dates before consuming amounts. Missing, boolean, nonnumeric, non-finite or non-positive eligible regular amounts make the analysis unavailable rather than silently becoming zero. Provider completeness, split/FX adjustment and unlabelled special detection are not certified here.

For growth and the yield numerator, group the latest N regular payments at a stable supported cadence (12 monthly, 4 quarterly, 2 semiannual or 1 annual) into equal payment-year buckets. Require enough full buckets for the requested CAGR. Infer cadence only from ex-date intervals, within distinct +/-20% median-gap bands; per-row provider `frequency` labels never veto an interval-supported cadence because they are inconsistent (a normal quarterly payment can be tagged `Irregular`). Require individual gaps within 0.5..1.5 nominal intervals and matched payments N places apart within 365.25 +/-31 days. For semiannual payers only, allow a matched-year spacing outside that band when the selected window covers exactly the requested consecutive calendar years with exactly two regular payments per year across the supplied history, and every selected row explicitly identifies a semiannual frequency. Keep the individual-gap and freshness checks; absent or conflicting frequency evidence does not qualify for this exception. Reject unsupported cadences, duplicate regular dates, missing-payment gaps and stale last payments (one interval plus min(31 days, half an interval)). If that check fails and recent rows contain `Irregular`-labelled payments, retry once without them (treated as supplementals) and report `dividend_supplementals_excluded`; if the retry also fails the analysis stays unavailable. This retains current ordinary raises without fixed 365-day boundary artifacts. These supported bounds are not proof of data completeness. The separate stability score uses regular cash in available completed calendar years, with streaks broken at year gaps.

Read `annual_dividend_basis` in result rows and JSON metadata (`regular_payment_year`). The value CLI also prints the basis; this is a latest regular-payment year, not a literal fixed-day TTM or a forward dividend.
