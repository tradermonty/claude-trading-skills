---
layout: default
title: VCP Screener
grand_parent: English
parent: Skill Guides
nav_order: 3
lang_peer: /ja/skills/vcp-screener/
permalink: /en/skills/vcp-screener/
---

# VCP Screener
{: .no_toc }

Screen the S&P 500 or all US-listed stocks for Mark Minervini's Volatility Contraction Pattern (VCP) and the related bases he buys. Each run reports strict VCPs, a broader list of setup candidates, a short Focus List to read first, and the names that broke out today.
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP Required</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/vcp-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/vcp-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

The VCP Screener automates detection of Mark Minervini's Volatility Contraction Pattern -- a technical base pattern that precedes many large stock advances. The pattern forms when a stock in a Stage 2 uptrend pulls back multiple times, with each successive correction getting shallower and the trading range getting tighter, indicating supply is being absorbed.

**What it solves:**
- Manually scanning hundreds of charts for VCP patterns is time-consuming and inconsistent
- The screener applies objective, quantitative criteria to identify patterns across the entire S&P 500
- Provides precise trade setups with pivot points, stop-loss levels, and risk percentages
- Separates entry-ready stocks from those still forming (developing patterns)
- Surfaces the bases Minervini actually buys, not only textbook VCPs: on his 2021 championship entries the
  former structure-only VCP benchmark found none, the broader setup-candidate tier found 15 of 20 (historical results, not re-estimated for #1381)
- Tells you what to read first (Focus List) and what broke out today (Breakouts Today)

**What a run gives you (historical 2026-11-30 close example, all US-listed stocks; counts predate #1381):**

| Section | What it is | Count |
|---|---|---|
| Breakouts Today | Closed above a tight pause or the setup pivot on >= 1.4x volume | 24 |
| Focus List | Setup candidates that are strong (12-month RS top half), near the pivot (-5% to +3%) and shallow (base <= 8%) | 54 |
| Setup Candidates | Relaxed VCP, cup with handle / cheat, or short base within -8% to +3% of the pivot | 246 |
| Strict VCP | Valid intact VCP, Pre-breakout/Breakout state, observed dry-up ratio <= 0.70; see "Finviz Charts" | 7 (former rule) |
| Quick Scan / Section A / Section B | The full ranked list by composite score (all analyzed names, split by `entry_ready`), with trade setups | top `--top` |

**3-Phase Pipeline:**
1. **Pre-Filter** -- Quote-based screening on price, volume, and 52-week position (~101 API calls)
2. **Trend Template** -- Minervini's 7-point Stage 2 filter using 260-day price histories (101 calls for 100 candidates and SPY)
3. **VCP Detection** -- Pattern analysis, contraction scoring, pivot calculation (no additional API calls)

---

## 2. Prerequisites

> An FMP API key is required. Live screening needs quotes and daily histories. The free plan can refuse quotes (HTTP 402/403) even with requests remaining. See [FMP plans]({{ '/en/getting-started/' | relative_url }}#fmp-plans).
{: .api_required }

**API Requirements:**
- **FMP API key** -- Set `FMP_API_KEY` or pass `--api-key`. `--universe-us` also needs `company-screener` access.
- Sign up: [https://site.financialmodelingprep.com/developer/docs](https://site.financialmodelingprep.com/developer/docs)

**Python Dependencies:**
- Python 3.7+
- `requests` (FMP API calls)

```bash
pip install requests
```

---

## 3. Quick Start

```bash
# Set your API key
export FMP_API_KEY=your_key_here

# Default: screen top 100 S&P 500 candidates
python3 skills/vcp-screener/scripts/screen_vcp.py --output-dir reports/

# All S&P 500 names, or every US-listed stock and ADR (about 2,300 API calls, 10-15 minutes)
python3 skills/vcp-screener/scripts/screen_vcp.py --full-sp500 --output-dir reports/
python3 skills/vcp-screener/scripts/screen_vcp.py --universe-us --output-dir reports/

# Or tell Claude:
# "Screen S&P 500 stocks for VCP patterns"
# "Scan all US stocks for VCP setups and show today's breakouts and the focus list"
```

The console prints Finviz chart links for each section; open them to check the charts.

---

## 4. How It Works

**Phase 1 -- Pre-Filter (Quote-Based):**
- Fetches current quotes for S&P 500 stocks
- Filters by price (above minimum), average volume (sufficient liquidity), and 52-week position
- Reduces the universe from ~500 to ~100 candidates
- Budget one constituents request and one quote request per group of up to five stocks (~101 calls for 500 symbols).

**Phase 2 -- Trend Template (Minervini's 7-Point Check):**
- Fetches 260-day price history for each pre-filtered stock
- Applies Minervini's Stage 2 trend template:
  - Price above 50-day and 150-day moving averages
  - 50-day MA above 150-day MA
  - 150-day MA above 200-day MA
  - 200-day MA trending up for at least 1 month
  - Price at least 30% above 52-week low
  - Price within 25% of 52-week high
  - Relative Strength Rank above 70
- Scores each stock (0-100) on trend template criteria
- Budget one history request for SPY and one per selected stock (101 calls for 100 candidates).

**Phase 3 -- VCP Detection (No Additional API Calls):**
- Analyzes price data for contraction patterns using ATR-based ZigZag swing detection
- Identifies successive tightening corrections (T1, T2, T3, etc.)
- Calculates: contraction depths, contraction ratios, volume dry-up, pivot price
- **Two-axis scoring** separates pattern quality (composite score) from execution readiness (execution state), preventing strong but extended stocks from receiving buy signals
- Composite scoring combines trend template score, VCP pattern quality, volume pattern, relative strength, and pivot proximity

---

**After Phase 3 -- Candidates, Focus and Breakouts (No Additional API Calls):**
- **Setup candidates:** a wider tier than the strict VCP. A base qualifies when the close is within -8% to +3% of
  its pivot and it is one of: a relaxed VCP, a cup with handle or cheat pause, or a short 2-4 week base right after
  a power move. Recent listings (30-199 sessions) are evaluated with a young-stock rule instead of being dropped.
- **Order:** candidates are ranked by 12-month return versus SPY, 50-day dollar volume and volume dry-up.
- **Focus:** candidates that are in the top half on 12-month strength, within -5% to +3% of the pivot, and on a base
  no deeper than 8% (so the stop can sit close) are marked `focus` and listed first.
- **Breakouts today:** a close above the high of the shortest tight pause (3-10 sessions, range <= 8%, quiet volume),
  or above yesterday's setup pivot, on volume of at least 1.4x the 50-day average. The early (pause) trigger also
  needs the close above the 50-day moving average.
- None of these change the strict VCP result, its composite score or its execution state.

**Universe options:** the default screens the top 100 S&P 500 names after the pre-filter; `--full-sp500` analyzes
every S&P 500 pass; `--universe-us` builds the list from the FMP company screener (NYSE, NASDAQ, AMEX common stocks
and ADRs, price > $10, volume > 200,000; about 2,300 names).

---

## 5. Usage Examples

### Example 1: Default S&P 500 VCP Scan

**Prompt:**
```
Screen for VCP patterns in the S&P 500
```

**What happens:** The screener runs the full 3-phase pipeline against the top 100 S&P 500 candidates. Takes about 2-3 minutes. Results are split into two sections:
- **Section A (Entry Ready):** Stocks within 3% of their pivot point with acceptable risk
- **Section B (Extended / Developing):** Stocks with VCP patterns that are either above pivot (extended) or still forming

---

### Example 2: Custom Universe

**Command:**
```bash
python3 skills/vcp-screener/scripts/screen_vcp.py \
  --universe AAPL NVDA MSFT AMZN META AVGO CRM ADBE \
  --output-dir reports/
```

**Why useful:** When you already have a watchlist from another source (e.g., CANSLIM Screener output) and want to check which stocks are forming actionable VCP setups.

---

### Example 3: Strict Quality Filter

**Command:**
```bash
python3 skills/vcp-screener/scripts/screen_vcp.py \
  --min-contractions 3 \
  --breakout-volume-ratio 2.0 \
  --trend-min-score 90 \
  --output-dir reports/
```

**Why useful:** Tightens detection criteria for higher-quality patterns. Requiring 3+ contractions and 2x breakout volume produces fewer candidates but with more textbook VCP characteristics. Best for conservative traders who want only the clearest setups.

---

### Example 4: Reading Contraction Details

A typical VCP output shows contraction analysis:

```
VCP Pattern: 3 contractions detected
  T1: -18.5% (base correction)
  T2: -11.2% (ratio: 0.61 -- good contraction)
  T3: -5.8%  (ratio: 0.52 -- excellent tightening)
Volume Dry-Up: 0.45 (55% below average -- strong supply exhaustion)
Pivot Price: $185.20
```

**Interpretation:**
- T1 at -18.5% establishes the base depth (within Minervini's 10-35% typical range)
- T2/T1 ratio of 0.61 shows meaningful contraction (below the 0.75 threshold)
- T3/T2 ratio of 0.52 shows accelerating tightening -- a hallmark of institutional accumulation
- Volume dry-up at 0.45 means volume dropped to 45% of average, indicating supply is exhausted
- The tighter the last contraction and the lower the volume, the more explosive the potential breakout

---

### Example 5: Entry-Ready vs Extended Stocks

The report separates stocks into two categories:

**Section A -- Entry Ready:**
- Price is within `--max-above-pivot` (default 3%) of the pivot
- Risk to stop-loss is within `--max-risk` (default 15%)
- Valid VCP pattern confirmed (unless `--no-require-valid-vcp` is set)
- These are actionable now

**Section B -- Extended / Developing:**
- Stocks that passed trend template but are extended above pivot
- Developing patterns that have not yet completed enough contractions
- These go on the watchlist for future entry opportunities

---

### Example 6: Trade Setup

For an entry-ready candidate, the report provides a complete trade setup:

```
NVDA (Score: 92.1 - Textbook VCP)
  Pivot: $185.20
  Current: $183.50 (0.9% below pivot)
  Stop-Loss: $171.40 (T3 low)
  Risk: 6.6%
  Risk/Reward at 2R: 13.2% upside target = $207.70
```

**How to use this:**
1. Set a buy order at or just above the pivot price ($185.20)
2. Set your stop-loss at $171.40 (below the lowest point of the last contraction)
3. Your initial risk is 6.6% of position value
4. Use Position Sizer to calculate the exact number of shares based on your account size and risk tolerance

### Example 7: Morning Routine on All US Stocks

```bash
python3 skills/vcp-screener/scripts/screen_vcp.py --universe-us --output-dir reports/
```

Read the report top-down:
1. **Breakouts Today** -- names that cleared a tight pause or their pivot on volume today. Check the chart and how far
   the close is above the level before acting; more than 5% above is extended.
2. **Focus List** -- strong, near-pivot, shallow-base candidates. These are the names to watch for a breakout.
3. **Setup Candidates** -- the full watchlist in rank order, for names the focus rule left out.
4. **Quick Scan, Section A and Section B** -- every analyzed name by composite score with trade setups, split by
   `entry_ready`. Strict VCPs are not a separate section: open the "Strict VCP" link under Finviz Charts, or run with
   `--strict` to keep only valid intact VCPs in Pre-breakout or Breakout state with reported dry-up ratio <= 0.70
   in these sections. This is the same predicate as the Strict VCP column and Finviz link. Missing volume cannot pass.
   A later daily low below the final contraction low or an omitted expanding contraction within the original
   base ceiling invalidates the old base even after recovery. A new valid base may qualify independently.

On 2026-11-30, ADPT and FENC left the setup table because they broke out (+4.6% and +4.8% above the pivot) and
appeared under Breakouts Today instead; CME appeared as an early break of a 3-day pause ($314.58) on 1.74x volume.

**Why it matters:** the list goes from about 2,300 names to a few dozen you can read before the open, without
dropping the base shapes Minervini actually buys.

---

## 6. Understanding the Output

Read `evaluation_coverage` first: reports show evaluated / total and a verdict of
`complete`, `partial` or `not_evaluable`. With incomplete coverage, zero candidates
means **undetermined**, not no opportunities. Valid filter rejections count as
evaluated; missing data, provider/plan failures and candidate-cap exclusions do
not. Full candidate evaluation needs 253 dated benchmark sessions and 30 dated stock sessions: each row needs a valid ISO date, dates must be distinct and newest-first (duplicate, undated or out-of-order history is not evaluated). Price/volume validity is checked only where consumed, not across every fetched value.
Displayed top-N and mode filters do not change these counts. This applies to
cross-sectional screening, not the historical single-ticker mode.

A candidate is also not evaluated when its newest session is more than 7 calendar days
older than SPY's (`stale_price_data`) or newer by more than 7 days (`benchmark_unavailable`).
If the provider's whole feed is old, this check cannot see it. Universe rows without a
usable symbol, and symbols that are unsafe to request, count as `invalid_data`.

**Historical mode:** the ticker is compared with SPY on equal dates. The scan exits 1
without a report when either history is missing, undated, out of order or too short, when
SPY ends more than 7 days before the ticker, or when SPY lacks one of the ticker's sessions.

**Consumed price-bar gaps:** Missing, non-finite, boolean or non-positive prices
make the affected component unavailable, never a zero-priced observation. Finite
zero volume remains valid. RS validates only return endpoints for both stock and
benchmark; Trend Template validates its moving-average windows; volume analysis
validates the 50-bar baseline, recent windows, contraction zones and price
comparisons; stale-price detection validates its selected H/L/C window. VCP pattern
H/L/C validation remains scoped to its lookback. Close-based components use
`adjClose` only when `close` is absent, not when it is explicitly invalid. Quote
liquidity preserves the existing `avgVolume`-or-session-`volume` selection,
including session fallback when average volume is zero.

Affected candidates are excluded before composite scoring/ranking. JSON records
symbol, dated reason and `data_gaps` in `metadata.price_bar_gap_exclusions`, not as
scored candidates in `results`. Markdown shows an incomplete-screening warning
and reason list; the console prints the exclusion count. Quote gaps identify the
quote and its supplied date, or explicitly say `quote (date unavailable)` instead
of inventing a session date. Healthy candidates and reports are unchanged.

Insufficient-length RS, Trend Template and volume inputs retain their original
zero-score/error returns without price-gap flags, matching pattern detection.
Direct analysis and historical scans keep that behavior; cross-sectional screening
still enforces its existing minimum-history requirement.

Historical scans fail explicitly before writing reports if a consumed window is
invalid. Quote synthesis validates every trailing year-window high/low, the
trailing 50 volumes and the as-of close; missing lows are not silently skipped.
RS/Trend Template/volume gaps also fail the scan rather than imply no detection.
Unused older values and future bars relative to the as-of date do not affect results.

The screener generates:
- `vcp_screener_YYYY-MM-DD_HHMMSS.json` -- Structured results for programmatic use
- `vcp_screener_YYYY-MM-DD_HHMMSS.md` -- Human-readable report

**Report sections:**
1. **Executive Summary** -- Number of candidates screened, VCPs found, entry-ready count
2. **Section A -- Entry Ready** -- Stocks near pivot with trade setups
3. **Section B -- Extended / Developing** -- Watchlist candidates
4. **For each stock:**
   - Composite score and rating (Textbook VCP 90+, Strong 80-89, Good 70-79, Developing 60-69)
   - Trend Template score (7-point check)
   - VCP contraction details (T1/T2/T3 depths and ratios)
   - Volume pattern (dry-up ratio)
   - Relative strength rank
   - Pivot price, stop-loss, and risk percentage

**Two-axis output:**

Each stock receives both a **quality rating** (pattern strength) and an **execution state** (entry timing). The final rating is capped by the execution state -- a Textbook-quality pattern that is Overextended will not get a buy signal.

| Execution State | Meaning | Max Rating |
|-----------------|---------|------------|
| Pre-breakout | Below pivot (ideal entry zone) | No cap |
| Breakout | 0-3% above pivot + volume confirmed | No cap |
| Early-post-breakout | 3-5% above pivot, OR 0-3% without volume | Strong VCP |
| Extended | 5-10% above pivot | Developing VCP |
| Overextended | >10% above pivot or >50% above SMA200 | Weak VCP |
| Damaged | Below SMA50 or stop level | No VCP |
| Invalid | Price < SMA50 < SMA200 | No VCP |

**Quality rating bands (before state caps):**

| Rating | Score | Action |
|--------|-------|--------|
| Textbook VCP | 90+ | Buy at pivot with aggressive sizing |
| Strong VCP | 80-89 | Buy at pivot with standard sizing |
| Good VCP | 70-79 | Buy on volume confirmation above pivot |
| Developing | 60-69 | Watchlist -- wait for tighter contraction |
| Weak / No VCP | <60 | Monitor only or skip |

---

### Setup candidates (broader tier)

Each analysis also carries a `setup_candidate` block, and the Markdown report lists these names
in a "Setup Candidates (broader tier)" table. The tier is wider than `valid_vcp`: a relaxed VCP or a
cup with handle / cheat pause whose close is within -8% to +3% of its pivot. Minervini treats
volatility contraction as a trait inside many named bases, so this tier surfaces bases he actually
bought that the strict VCP misses. On his 2021 US Investing Championship entries it recalls 15 of 20
judgeable entries (the former structure-only benchmark recalled 0 of 17; these figures predate #1381). It is a watchlist, not a buy signal, and it does
not change `valid_vcp`, the composite score or the execution state.

A third type, `short_base`, catches a 2-4 week base right after a power move (>= 20% advance,
<= 20% drawdown, volume drying up). It is tried only when the VCP variant and the cup are not at a
pivot; on 132 Minervini entries it surfaced 21 the other types missed, including TGTX on 2026-11-24.

Recent listings with 30-199 sessions cannot pass the 200-day Trend Template; they are analyzed only
when the close is within 25% of the high since listing, and are marked `young_stock: true`.
See `references/minervini_setup_taxonomy.md` for the definitions.

The table is ordered by `setup_candidate.rank`: the mean of three percentile ranks among the day's
candidates, the 12-month return minus SPY's, 50-day average dollar volume, and volume dry-up
(10-day / 50-day). Names whose 12-month RS is in the top half, whose close is within -5% to +3% of
the pivot, and whose base is at most 8% deep are marked `focus` and listed first under "Focus List".
In research on periods not used to choose the rule, the focus list kept about a third of the
candidates and 13 of 17 Minervini entries (about 6 by chance). It is a reading list, not a buy signal.

**Breakouts today.** `early_entry` flags a close above the high of the shortest tight pause in the prior
3-10 sessions (range <= 8%, quiet volume) on volume of at least 1.4x the 50-day average; `breakout_today`
flags a close above yesterday's setup-candidate pivot on the same volume rule. Such names are listed
under "Breakouts Today", because they often leave the setup table on the breakout day. Across 132
Minervini entries the early trigger fired around 52 of them, versus about 9.6 by chance; performance
after the breakout was not measured.

The report also carries Finviz chart links (`finviz_urls` in JSON, "Finviz Charts" in Markdown,
and the console) for the strict VCP names and for the setup tier in rank order, 50 symbols per URL.

## 7. Tips & Best Practices

- **Volume confirmation is critical.** A breakout above the pivot on volume below average is suspicious. Look for breakout volume at least 1.5x the 50-day average (the default threshold).
- **Tighter is better.** The best VCPs show T3 (or final contraction) depth under 10%. When the stock barely moves despite market volatility, supply is truly exhausted.
- **Check the broader market.** VCP breakouts have the highest success rate in confirmed market uptrends. Combine with Market Environment Analysis or Breadth Chart Analyst to verify conditions.
- **Do not chase extended stocks.** If a stock is more than 5% above its pivot, the risk/reward ratio deteriorates significantly. Wait for a pullback to the pivot or for a new pattern to form.
- **Start with Focus List and Breakouts Today.** They are the short lists. The full setup table is a watchlist, not a
  buy list.
- **Respect the validation limits.** The candidate, focus and breakout rules were checked against Minervini's past
  entries (they appear on his buy days far more often than chance), but performance after the breakout was not
  measured. Treat them as a reading order, not a forecast.
- **Use prebreakout mode for focused output.** The `--mode prebreakout` flag shows only entry-ready candidates, filtering out noise from extended or developing patterns.
- **Adjust parameters for research.** The default parameters work well for most market conditions. Tighten `--min-contractions` and `--breakout-volume-ratio` in choppy markets; loosen them in strong uptrends.

---

## 8. Combining with Other Skills

| Workflow | Steps |
|----------|-------|
| **CANSLIM + VCP** | Run CANSLIM Screener to identify growth leaders with strong fundamentals, then check for VCP setups via VCP Screener. Stocks that score high on both are the strongest candidates |
| **VCP + Technical Analyst** | After VCP Screener identifies entry-ready candidates, use Technical Analyst for detailed chart confirmation -- support/resistance, volume profile, and broader pattern context |
| **VCP + Position Sizer** | Feed the pivot and stop-loss from VCP output directly into Position Sizer to calculate risk-based share count: `--entry 185.20 --stop 171.40 --account-size 100000 --risk-pct 1.0` |
| **Pre-filter with FinViz** | Use FinViz Screener to build a custom universe (e.g., `ta_sma50_pa,ta_sma200_pa,ta_highlow52w_b0to10h,sh_relvol_o1.5`), then pass those tickers to VCP Screener with `--universe` |
| **Market timing** | Only trade VCP breakouts when Breadth Chart Analyst and Uptrend Analyzer confirm healthy market breadth. Avoid entries when distribution signals are active |

---

## 9. Troubleshooting

### Few or no VCPs found

**Possible causes:**
- Market is in a correction phase (most stocks are in Stage 1 or Stage 4, not Stage 2)
- Parameters are too strict for current conditions

**Fix:**
- Check market conditions with Breadth Chart Analyst -- VCPs form primarily in Stage 2 uptrends
- Try `--trend-min-score 80` (looser trend filter)
- Try `--min-contractions 2` (default) instead of 3
- Expand the universe with `--full-sp500`, or to US-listed stocks and ADRs with `--universe-us` (about 2,300 API calls).

### API rate limit (429 error)

For 500 stocks and 100 candidates, budget about 202 API calls before retries or fallbacks.
- Phase 1 uses one constituents request and 100 quote batches.
- Phase 2 uses 100 stock histories and one SPY history.

Check your plan’s reset time. For the default scan, `--max-candidates 50` reduces history requests. `--full-sp500` and `--universe-us` ignore this cap.

### "Stale" stocks with ATR below threshold

Stocks with minimal price movement (average true range < 1% of price) are filtered out by the `--min-atr-pct` flag (default: 1.0%). These may include stocks being acquired, penny stocks, or low-liquidity names. This filter prevents false VCP detections in effectively dead stocks.

---

## 10. Reference

### CLI Arguments

| Argument | Required | Default | Description |
|----------|----------|---------|-------------|
| `--api-key` | No | `$FMP_API_KEY` | FMP API key |
| `--max-candidates` | No | `100` | Max stocks for full VCP analysis after pre-filter |
| `--top` | No | `20` | Top results in report |
| `--output-dir` | No | `.` | Output directory |
| `--universe` | No | S&P 500 | Custom symbols to screen |
| `--full-sp500` | No | `false` | Analyze every S&P 500 stock that passes the pre-filter |
| `--universe-us` | No | `false` | Screen US-listed common stocks and ADRs (NYSE, NASDAQ, AMEX; price > $10, volume > 200k) from the FMP company screener; about 2,300 API calls, 10-15 minutes. Cannot be combined with `--universe` |
| `--mode` | No | `all` | Output mode: `all` or `prebreakout` (entry-ready only) |
| `--max-above-pivot` | No | `3.0` | Max % above pivot for entry-ready classification |
| `--max-risk` | No | `15.0` | Max risk % for entry-ready |
| `--min-atr-pct` | No | `1.0` | Min avg daily range % to exclude stale stocks |
| `--min-contractions` | No | `2` | Minimum contractions for valid VCP (2-4) |
| `--t1-depth-min` | No | `8.0` | Minimum T1 correction depth % |
| `--breakout-volume-ratio` | No | `1.5` | Breakout volume vs 50d avg ratio |
| `--trend-min-score` | No | `85.0` | Minimum trend template score for Phase 2 |
| `--atr-multiplier` | No | `1.5` | ATR multiplier for ZigZag swing detection |
| `--contraction-ratio` | No | `0.75` | Max ratio for successive contractions |
| `--min-contraction-days` | No | `5` | Minimum days per contraction |
| `--lookback-days` | No | `120` | VCP pattern lookback window in days |
| `--ext-threshold` | No | `8.0` | SMA50 distance % where extended penalty starts |
| `--no-require-valid-vcp` | No | `false` | Do not require valid_vcp for entry-ready |
| `--max-sma200-extension` | No | `50.0` | Max % above SMA200 before Overextended state |
| `--wide-and-loose-threshold` | No | `15.0` | Final contraction depth % for wide-and-loose flag |
| `--strict` | No | `false` | Valid VCP, Pre-breakout/Breakout, dry-up <= 0.70; contraction tuning is separate |

### Scoring Components

| Component | Weight | Description |
|-----------|--------|-------------|
| Trend Template | 25% | Minervini's 7-point Stage 2 check |
| VCP Pattern | 25% | Contraction quality, depth ratios, tightness |
| Volume Pattern | 20% | Dry-up ratio (lower = better supply exhaustion) |
| Pivot Proximity | 15% | Distance from calculated pivot point |
| Relative Strength | 15% | Minervini-weighted performance vs S&P 500 |
