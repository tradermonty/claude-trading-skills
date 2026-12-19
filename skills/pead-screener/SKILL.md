---
name: pead-screener
description: Screen post-earnings gap-up stocks for PEAD (Post-Earnings Announcement Drift) patterns. Analyzes weekly candle formation to detect red candle pullbacks and breakout signals. Supports two input modes - FMP earnings calendar (Mode A) or earnings-trade-analyzer JSON output (Mode B). Use when user asks about PEAD screening, post-earnings drift, earnings gap follow-through, red candle breakout patterns, or weekly earnings momentum setups.
---

# PEAD Screener - Post-Earnings Announcement Drift

Screen post-earnings gap-up stocks for PEAD (Post-Earnings Announcement Drift) patterns using weekly candle analysis to detect red candle pullbacks and breakout signals.

## When to Use

- User asks for PEAD screening or post-earnings drift analysis
- User wants to find earnings gap-up stocks with follow-through potential
- User requests red candle breakout patterns after earnings
- User asks for weekly earnings momentum setups
- User provides earnings-trade-analyzer JSON output for further screening

## Prerequisites

### Missing price bars

Treat a `PriceBarGap` as an unavailable candidate, not a weak setup. Validate
the consumed earnings-gap endpoints, weekly OHLCV bars and latest 20 liquidity
bars without dropping sessions or substituting zero. Missing, non-finite,
boolean and non-positive prices are invalid; zero volume remains valid.
Exclude affected symbols before ranking or generating entry/stop levels, and
read the dated reasons in JSON `metadata.price_bar_gap_exclusions` and Markdown.
Ignore invalid pre-earnings OHLC when the earnings week is present. Validate
pre-earnings volume only when consumed by the red-candle surrounding-week average,
the breakout's prior-four-week baseline, or the latest 20 daily liquidity bars.
Continue screening healthy symbols. Healthy-data scores are unchanged.
Absent history retains the existing insufficient-data behavior.

### API setup

- FMP API key (set `FMP_API_KEY` environment variable or pass `--api-key`)
  ```bash
  export FMP_API_KEY=your_api_key_here
  ```
- `--max-api-calls` limits requests per run (default 200). FMP account quotas apply separately.
- For Mode B: earnings-trade-analyzer JSON output file with schema_version "1.0"

## Workflow

### Step 1: Prepare and Execute Screening

Run the PEAD screener script in one of two modes:

**Mode A (FMP earnings calendar):**
```bash
# Default: last 14 days of earnings, 5-week monitoring window
python3 skills/pead-screener/scripts/screen_pead.py --output-dir reports/

# Custom parameters
python3 skills/pead-screener/scripts/screen_pead.py \
  --lookback-days 21 \
  --watch-weeks 6 \
  --min-gap 5.0 \
  --min-market-cap 1000000000 \
  --output-dir reports/
```

**Mode B (earnings-trade-analyzer JSON input):**
```bash
# From earnings-trade-analyzer output
python3 skills/pead-screener/scripts/screen_pead.py \
  --candidates-json reports/earnings_trade_analyzer_YYYY-MM-DD_HHMMSS.json \
  --min-grade B \
  --output-dir reports/
```

**Scheduled US-equity routine pitfall:** Prefer Mode B for pre-market / US-equity cron briefs after running `earnings-trade-analyzer`. Mode A can pull the global FMP earnings calendar, spend the API budget on non-US symbols, and return weak/non-actionable foreign listings before reaching the intended US watchlist. If Mode A is used anyway and the script reports budget trimming or non-US symbols, mark PEAD output as degraded and treat it as manual-review only rather than a clean candidate source.

Mode B requires a readable UTF-8 JSON object with `schema_version: "1.0"`
and at least one valid record in `results`. Read, parse or validation failures
print a concise `ERROR` to stderr, exit 1 and create no report. Correct the
named input file using the reported parse position or record/field warning;
diagnostics do not dump its contents. Invalid records are skipped when valid
ones remain. An empty `results` list is invalid input; valid records all below
`--min-grade` instead keep the existing exit 0 / `no_input_candidates` behavior.

If the local budget runs out before the CLI can evaluate even one eligible
candidate using historical prices, it exits 1 without writing reports and prints
`ZERO_RESULT_REASON=history_budget_exhausted` to stderr. This includes
a blocked retry or fallback on the first lookup.
The final request can still return usable prices and produce a successful report,
even when the gap filter removes all candidates.

Mode A requests prices by descending market cap, breaking ties by ascending
symbol. Mode B preserves input order after grade filtering. JSON `metadata`
and Markdown show `candidates_eligible`, `candidates_retained` and
`candidates_omitted_by_budget` before gap filtering and `--top`. If any
candidate is omitted, `budget_status` is `partial` and the full result is
undetermined. A `complete` budget status can still include missing prices.
Timing counts cover only retained candidates in Mode A and stay null in Mode B.

### Step 2: Review Results

Read the JSON `evaluation_coverage` block alongside the Markdown and console
counts. The denominator includes all candidates eligible for price history
before budget trimming or `--top`. Mode A counts unique symbols passing the
market cap filter. Mode B counts validated earnings records passing the grade
filter, including separate events for one symbol. Check the upstream report
separately for gaps in its own coverage. Mode B needs at least one bar on or
after a before-open announcement date. After-close or unknown timing requires
a later session. The announcement date itself may precede the history window.

A completed analysis or a measured rejection by `--min-gap` counts as evaluated.
Missing or unusable histories and budget omissions appear in
`not_evaluated_reasons`. When the verdict is `partial` or `not_evaluable`,
report an empty list as **undetermined** even if `budget_status` is `complete`.

1. Read the generated JSON and Markdown reports
2. Load `references/pead_strategy.md` for PEAD theory and pattern context
3. Load `references/entry_exit_rules.md` for trade management rules

### Step 3: Present Analysis

For each candidate, present:
- Stage classification (MONITORING, SIGNAL_READY, BREAKOUT, EXPIRED)
- Weekly candle pattern details (red candle location, breakout status)
- Composite score and rating
- Trade setup: entry, stop-loss, target, risk/reward ratio
- Liquidity metrics (ADV20, average volume)

### Step 4: Provide Actionable Guidance

Based on stages and ratings:
- **BREAKOUT + Strong Setup (85+):** High-conviction PEAD trade, full position size
- **BREAKOUT + Good Setup (70-84):** Solid PEAD setup, standard position size
- **SIGNAL_READY:** Red candle formed, set alert for breakout above red candle high
- **MONITORING:** Post-earnings, no red candle yet, add to watchlist
- **EXPIRED:** Beyond monitoring window, remove from watchlist

## Output

- `pead_screener_YYYY-MM-DD_HHMMSS.json` - Structured results with stage classification
- `pead_screener_YYYY-MM-DD_HHMMSS.md` - Human-readable report grouped by stage

### Unknown earnings timing

FMP does not confirm a bmo/amc session for every earnings row; unconfirmed
rows carry `earnings_timing: "unknown"` in Mode A and the price gap
calculation assumes the AMC window as a fallback. The Mode A report shows
`timing_unknown_count` out of `timing_candidates_total` so this assumption
stays visible (Mode B reports `n/a` since timing is inherited from the input
JSON).

## Resources

- `references/pead_strategy.md` - PEAD theory and weekly candle approach
- `references/entry_exit_rules.md` - Entry, exit, and position sizing rules
