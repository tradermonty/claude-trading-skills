---
name: ibd-distribution-day-monitor
description: Detect IBD-style Distribution Days for QQQ/SPY (close down at least 0.2% on higher volume), track 25-session expiration and 5% invalidation, count d5/d15/d25 clusters, classify market risk (NORMAL/CAUTION/HIGH/SEVERE), and emit TQQQ/QQQ exposure recommendations. Use after market close, before TQQQ exposure changes, or as input to FTD/market-state frameworks. Does not execute trades.
---

# IBD Distribution Day Monitor

## Instrument identity (#765)

QQQ is a Nasdaq-100 ETF proxy, not the Nasdaq Composite (`^IXIC`). SPY is an ETF proxy, not `^GSPC`. DD counts use the named symbol's own price and volume; ETF counts are not official index counts. Select explicit symbols with `--symbols`; missing data must not trigger substitution or a mixed series. The risk classes and TQQQ policy are this tool's separate heuristics, not a calibrated FTD success probability (calibration remains #676).

## Purpose
Detect IBD-style Distribution Days for major market ETFs (QQQ as Nasdaq proxy, SPY as S&P 500 proxy) and produce a daily market deterioration signal plus a TQQQ/QQQ exposure recommendation. Designed for post-market review.

## When to Use
Invoke this skill:
- Daily after the US market close.
- Before increasing TQQQ exposure or rebalancing leveraged positions.
- When evaluating whether an uptrend is becoming vulnerable to a correction.
- As an upstream input to FTD (Follow-Through Day) detection or other market-state frameworks.

Do NOT use this skill to:
- Execute trades or modify orders.
- Generate discretionary market predictions outside of the IBD ruleset.

## Prerequisites

- **FMP API key:** Required. Pass `--api-key`, set `config.data.api_key`, or set the `FMP_API_KEY` environment variable, in that priority order.
- **Other API keys:** None used.
- **Python:** 3.9+ with `PyYAML>=6.0` and `requests>=2.31.0` (see `requirements.txt`).

## Inputs
- Symbols (default: QQQ, SPY) and lookback (default 80 trading sessions).
- Optional `--as-of YYYY-MM-DD` for backtesting against a historical session.
- Optional `--config` for a readable UTF-8 YAML mapping. Empty/null documents use defaults. Configuration read/parse errors and invalid top-level, `data`, `strategy_context` or `indexes` shapes return exit 1 on stderr before provider access; correct the file/path and retry. YAML error diagnostics do not echo file contents.
- Strategy context: instrument (TQQQ or QQQ), current exposure %, base trailing stop %.
- FMP API key via `--api-key`, `config.data.api_key`, or `FMP_API_KEY` env var (in that priority order).

## Core Rules
A Distribution Day is detected when:
1. Today's close is at least 0.2% below yesterday's close.
2. Today's volume is greater than the reference session's volume. Normally the reference is yesterday; on an early-close (half-day) session and the session after it, it is the most recent full-length session from the vendored XNYS calendar. The affected record carries `volume_reference: "previous_full_session"` and `volume_reference_date`.

A Distribution Day is removed from the active count when either:
- More than 25 trading sessions have elapsed since the DD.
- The index has gained 5% from the DD close (using post-DD high by default; configurable to close-source).

Today's DD is never invalidated immediately because there are no post-DD sessions to evaluate the 5% gain against.

## Counting Conventions

Optional stalling days (off by default; the definition varies by source). CLI flags `--stalling-dd on|off`, `--stalling-max-gain-pct 0..1.0` (default 0.4) and `--stalling-require-lower-half on|off` (default on) fall back to the environment variables `FTD_STALLING_DD`, `FTD_STALLING_MAX_GAIN_PCT` and `FTD_STALLING_REQUIRE_LOWER_HALF`. When on, a day that is not a normal DD, changes by more than -0.2% and at most the max gain, has volume strictly above the previous session and (by default) closes in the lower half of a valid range is counted as a DD with `kind: "stalling"` (normal ones are `distribution`; the field is emitted only when stalling days are enabled). Stalling days expire like normal DDs. With the options off the output is unchanged.

- `d5_count` / `d15_count` / `d25_count` count active records with `age_sessions <= N`.
- This means **N+1 sessions** are inspected (age 0..N inclusive). Reports therefore say "within N elapsed sessions" rather than "直近 N 取引日" to avoid ambiguity.

### Reading d25 in context

In the historical index replay reported in [#676](https://github.com/tradermonty/claude-trading-skills/issues/676), the decline and volume rule fired about once in five sessions. That suggests about 5.2 raw detections in 26 sessions before invalidation. SEVERE was common in that sample. The frequencies for `^GSPC` and `^IXIC` do not establish rates for SPY or QQQ, which have their own volume series.

Read the per-symbol `d25_percentile` alongside the counts. It compares the current active count with the 50 preceding sessions, giving ties half weight. Incomplete evidence yields `null`. The percentile describes recent history only. It does not change the risk level or the exposure policy. Use the report as one input to a risk review. See [the methodology](references/ibd_distribution_methodology.md) before interpreting an alert.

## Risk Classification
| Risk | Trigger |
|------|---------|
| NORMAL | `d25 <= 2` |
| CAUTION | `d25 >= 3` |
| HIGH | `d25 >= 5` OR `d15 >= 3` OR `d5 >= 2` |
| SEVERE | `d25 >= 6` OR `d15 >= 4` OR (`market_below_21ema_or_50ma` AND `d25 >= 5`) |

If session dates differ, `overall_risk_level` is `UNAVAILABLE` and `as_of` is null. Check `audit.session_dates` and `audit.lagging_symbols`. The monitor blocks increases and retains reductions and stop limits from the highest individual risk. Use the latest session for each symbol by default. If a loaded history lacks the requested `--as-of YYYY-MM-DD` session, the CLI names the symbol and date and exits 1 without writing reports.

When QQQ and SPY share an evaluation date, QQQ-weighted overall logic applies (TQQQ-aware): a single SEVERE escalates to SEVERE; QQQ HIGH escalates to overall HIGH; QQQ NORMAL + SPY HIGH still escalates to HIGH (broad-market spillover).

## TQQQ Exposure Policy
| Risk | Action | Target Exposure | Trailing Stop |
|------|--------|-----------------|---------------|
| NORMAL | HOLD_OR_FOLLOW_BASE_STRATEGY | 100% | base |
| CAUTION | AVOID_NEW_ADDS | 75% | min(base, 7%) |
| HIGH | REDUCE_EXPOSURE | 50% | min(base, 5%) |
| SEVERE | CLOSE_TQQQ_OR_HEDGE | 25% | min(base, 3%) |

QQQ uses a less aggressive policy (HIGH=75%, SEVERE=50%) since it lacks 3x leverage.

## Workflow
1. Load OHLCV for the configured symbols via FMP (`get_historical_prices`).
2. Validate data quality; record skipped sessions in audit.
3. Rebase via `prepare_effective_history` so `effective_history[0]` is the evaluation session.
4. Detect raw Distribution Days; enrich with `high_since`, invalidation event, and status.
5. Count `d5` / `d15` / `d25` active records.
6. Compute 21EMA and 50SMA filters; flag `market_below_21ema_or_50ma` (None if data insufficient).
7. Classify each index and combine only same-session readings using the QQQ-weighted policy.
8. Generate portfolio action for the configured instrument.
9. Write JSON + Markdown reports to `--output-dir` with API keys redacted.

## Outputs
Saved to `reports/` (or `--output-dir`):
- `ibd_distribution_day_monitor_YYYY-MM-DD_HHMMSS.json`
- `ibd_distribution_day_monitor_YYYY-MM-DD_HHMMSS.md`

JSON is UTF-8 with `ensure_ascii=False` (Japanese explanations preserved). Sensitive keys (`api_key`, `fmp_api_key`, `token`, etc.) are redacted automatically.

## Operating Principles
- Do not override the IBD rule definitions unless `config/default.yaml` is changed deliberately.
- Always explain which dates contributed to the active count.
- Treat missing or unreliable volume data as a warning (audit_flag), not as a Distribution Day.
- If the FMP plan refuses a symbol's price history (HTTP 402 premium/restricted endpoint, or 403 legacy after the fallback), keep the run for the other indexes but report the symbol in `audit.symbols_unavailable` (`reason: plan_gated`) and in the Markdown audit block. A plan restriction is not a market result.
- Do not place trades. The portfolio action is a risk-management suggestion, not an execution instruction.

## CLI
```bash
python3 skills/ibd-distribution-day-monitor/scripts/ibd_monitor.py \
  --symbols QQQ,SPY \
  --lookback-days 80 \
  --instrument TQQQ \
  --current-exposure 100 \
  --base-trailing-stop 10 \
  --output-dir reports/
```

## API Requirements
FMP API key required. The call volume of a daily QQQ + SPY run is small, but on the free plan QQQ history can be refused (HTTP 402/403) while SPY works. The run then reports the symbol as plan-gated instead of a clean market read, and a paid plan may be needed (see `docs/en/getting-started.md#fmp-plans`).

## Related Skills
- `ftd-detector`: Bottom confirmation via Follow-Through Days (counterpart of this top-side signal).
- `market-top-detector`: Composite 0-100 top probability score using O'Neil distribution + other components.
- `position-sizer`: Convert risk-management recommendations into share counts.

## Close-price quality and incomplete evidence

Accept finite positive numeric closes (including numeric strings). Treat missing/null, boolean, nonnumeric, non-finite, zero and negative closes as unavailable. Retain their dated session slots: never join sessions across a price gap for DD detection, age counting or moving averages. Audit skipped calculations by date. EMA requires valid closes throughout its input history; SMA requires a valid latest-period window. Unavailable or overflowed MA comparisons and the combined filter are null, not bearish signals.

Historical `--as-of` reports audit only the effective history; future close defects do not affect historical exposure decisions. Overflowed price returns or DD invalidation thresholds are null with audit evidence; an unavailable threshold cannot invalidate a DD. Counts/risk from incomplete prices are observations, not evidence of safety. If either effective index has invalid closes or non-finite derived price arithmetic, block exposure increases (`AVOID_NEW_ADDS`, target capped at current exposure); preserve policy reductions and trailing stops. See `invalid_close_data`, `non_finite_price_arithmetic`, `non_finite_moving_average` and `incomplete_price_evidence_no_adds` in the audit. Repair/re-fetch the affected dates before using the report to increase exposure. This close-price guard does not validate every volume/high field or certify market-data completeness.

## One bar per trading day (#921)

DD ages, windows and counts index rows positionally, so the effective history (after `--as-of` slicing) is checked in `scripts/session_sequence.py` before detection. An exact duplicate of the adjacent row (same session day, read from the first ten characters of `date`, and the same values) is dropped, keeping the first; it is listed in `skipped_sessions` as `duplicate_session_dropped` with audit flag `duplicate_sessions_dropped`. A duplicate alone does not set `incomplete_price_evidence_no_adds`. A same-date row with different values, a row dated later than the row before it (out of order), an invalid date, or a date after today in New York makes that symbol unavailable: `symbols_unavailable` gets `reason: session_sequence_error` with a "Data error: ..." detail naming the date, the audit gets `session_sequence_error` and `incomplete_price_evidence_no_adds`, and exposure increases are blocked. Other symbols still run; if none remain the run exits 1. The `insufficient_lookback` minimum is rechecked after duplicates are dropped. `--as-of` is matched on the same session day, so a same-day row in another date format is validated rather than sliced away.
