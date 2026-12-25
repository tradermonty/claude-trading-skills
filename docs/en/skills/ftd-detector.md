---
layout: default
title: "FTD Detector"
grand_parent: English
parent: Skill Guides
nav_order: 24
lang_peer: /ja/skills/ftd-detector/
permalink: /en/skills/ftd-detector/
---

# FTD Detector

## Lifecycle and quality contract (#765 review)

The rally failure anchor is the rally low, the low of the pullback the attempt started
from (the lowest low of that pullback through Day 1, inclusive, frozen on Day 1): an intraday low strictly below it fails
the rally, before and after an FTD. A segment restarts at a failure or an invalidation bar, so the reference is not the lowest low of the whole correction. An FTD is valid on Day 4-10 only: with no FTD by Day 10 the attempt expires on Day 11 (RALLY_FAILED) and a new segment starts at that bar. A down close arms a fresh count (an arming bar is never Day 1), and the new attempt's reference is the lowest low from the expiry bar through its Day 1. The Day 1 low is informational. The model replays the whole history
(500 sessions fetched) oldest to newest with carried state, so a confirmed FTD stays
confirmed until a defined event ends it. `market_status` maps the result onto IBD's
three tiers (`confirmed_uptrend`, `uptrend_under_pressure`, `market_in_correction`, or
null when undetermined); stalling days can optionally count as distribution days (`FTD_STALLING_DD=on`, off by default, `FTD_STALLING_MAX_GAIN_PCT` 0-1.0 default 0.4, `FTD_STALLING_REQUIRE_LOWER_HALF` on/off default on; the definition varies by source); an FTD or a new high leaves a correction. A new high without an FTD gives state `UPTREND_RESUMED` (`cycle.resumed_without_ftd`), as IBD resumes an uptrend when an index closes at a new high; the new-high reference is the tuning knob `FTD_RESUME_NEW_HIGH` (`pre_correction_high` default, `52w`, `replay_high`, `off`; uncalibrated). A close below the 50-session SMA
puts a confirmed uptrend under pressure only after the index has closed above it once since the FTD. The uptrend ends on 6+ distribution days with a close below the 50-day line (tuning knobs `FTD_CORRECTION_DD_COUNT`, integer 6-10, default 6, and `FTD_CORRECTION_MIN_DRAWDOWN_PCT`, 0-9.99, default 0 = none, make it stricter), or on a 10%
drawdown from the post-FTD peak. Secondary sources describe IBD's trigger variously (one cites the
21-day EMA); the 50-day line avoids declaring corrections on shallow pullbacks, and the
thresholds (5 and 6 distribution days, 50-session SMA, 10% drawdown) are unverified model choices. See
`references/ftd_methodology.md`.
A close below the FTD candle low warns rather than fails the rally. Pressure caps
the published numerical quality score at 59, a conservative heuristic rather than
an empirically calibrated threshold. Below 40 is Very weak FTD, not automatic failure.
Portfolio sizing remains Not assessed. All source identities follow the selected
index or explicit ETF proxy. Missing older-rally reference evidence is unavailable.
{: .no_toc }

Detects Follow-Through Day (FTD) signals for market bottom confirmation using William O'Neil's methodology. Dual-index tracking (S&P 500 + NASDAQ) with state machine for rally attempt, FTD qualification, and post-FTD health monitoring. Use when user asks about market bottom signals, follow-through days, rally attempts, re-entry timing after corrections, or whether it's safe to increase equity exposure. Complementary to market-top-detector (defensive) - this skill is offensive (bottom confirmation).
{: .fs-6 .fw-300 }

<span class="badge badge-api">FMP Required</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/ftd-detector.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/ftd-detector){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

FTD Detector identifies market bottom signals using William O'Neil's Follow-Through Day methodology. It tracks S&P 500 and Nasdaq Composite (^IXIC), or an explicitly selected QQQ proxy simultaneously through a state machine that progresses from correction to rally attempt to FTD confirmation, with post-FTD health monitoring including distribution day counting, invalidation detection, and power trend analysis.

---

## 2. When to Use

- User asks "Is the market bottoming?" or "Is it safe to buy again?"
- User observes a market correction (3%+ decline) and wants re-entry timing
- User asks about Follow-Through Days or rally attempts
- User wants to assess if a recent bounce is sustainable
- User asks about increasing equity exposure after a correction
- Market Top Detector shows elevated risk and user wants bottom signals

---

## 3. Prerequisites

- **FMP API Key:** Live runs need a key with history and quote access for the selected symbols. With `--input-dir`, supply a previously obtained snapshot instead.
- **Python 3.8+:** With `requests` library installed.
- **API Budget:** About 4 live calls before retries. Saved snapshots use 0 calls.

---

## 4. Quick Start

```bash
python3 skills/ftd-detector/scripts/ftd_detector.py --api-key $FMP_API_KEY
```

---

## 5. Workflow

### Phase 1: Execute Python Script

Run the FTD detector script:

```bash
python3 skills/ftd-detector/scripts/ftd_detector.py --api-key $FMP_API_KEY
```

The script will:
1. Fetch S&P 500 (^GSPC) and Nasdaq Composite (^IXIC) historical data (500 trading sessions; the whole history is replayed) from FMP API
2. Fetch current quotes for both indices
3. Run dual-index state machine (correction → rally → FTD detection)
4. Assess post-FTD health (distribution days, invalidation, power trend)
5. Calculate quality score (0-100)
6. Generate JSON and Markdown reports

**API Budget:** About 4 live calls before retries. Check access for both symbols. `--input-dir` reads an existing snapshot without API calls.

### Phase 2: Present Results

Present the generated Markdown report to the user, highlighting:
- Current market state (correction, rally attempt, FTD confirmed, etc.)
- Quality score and signal strength
- Exposure not assessed; breadth, leadership and portfolio context are separate
- Key watch levels (rally low, FTD day low)
- Market status (IBD three tiers)
- Post-FTD health (distribution days, power trend)

**Data gaps.** A missing or non-finite close/volume is never read as 0, and bars are never dropped (dropping one can fabricate an FTD). Every run writes:

- `data_gap` (bool, top level and in `market_state`): true when an index replay hit a bad bar it could not restart past (a bad close, volume or low restarts the replay after it, which needs 60 clean sessions) or a post-FTD check hit a bad bar.
- `data_quality`: per index, the window check (`window_sessions`, `bad_bars`, `bad_dates`, `latest_bad`), plus `sp500.power_trend_bad_bars` for the power-trend input (counted only when the power trend runs, 50+ bars). Each index block also has `error` when its analysis failed ("Insufficient data" or "Data gap: ...").

When the two histories end on different sessions, `market_state.session_mismatch` records both dates, the lagging instrument and the reason. Each index retains its own state and `last_session_date`. The combined state is `NO_SIGNAL` with `data_gap: true`, a null market status and unavailable quality. Refresh the lagging history before acting. Aligned historical snapshots remain valid even when the cutoff is later.

An index with missing required close/volume is reported as `NO_SIGNAL` with null prices, and no FTD logic runs for it. A lifecycle-low gap also makes the per-index state unavailable (`NO_SIGNAL`, `data_gap: true`), but known prices and already-established event evidence may remain visible for transparency. The run's `combined_state` is then reported as `NO_SIGNAL` with `data_gap: true`, meaning state unavailable rather than uptrend, with no FTD index and no post-FTD checks. The other index is never promoted, because the gap could hide the gapped index's own, possibly invalidated, FTD. Each index's own analysis stays in the JSON, and the Markdown headline reads "State unavailable (data gap)". If any index or a post-FTD check is gapped, the quality score is **Unavailable**: `total_score` 0 (always an int), signal `Unavailable: data gap`, exposure `Not assessed`. The Markdown shows "Unavailable (reason)" and an Action Guidance line "Data gap: confirmation unavailable — do not increase exposure on this signal". A power-trend-only gap shows the power trend as Unavailable without changing the score. A zero volume counts as missing data (for the selected index/ETF instruments it is a provider gap), unlike earlier versions. On an early-close (half-day) session and the session after it, the volume comparison uses the most recent full-length session from the vendored XNYS calendar; the affected FTD or post-FTD distribution record carries `volume_reference` with basis `previous_full_session` and the reference date.

### Phase 3: Contextual Guidance

Based on the market state, provide additional guidance:

**If FTD Confirmed (score 60+):**
- Suggest looking at leading stocks in proper bases
- Reference CANSLIM screener for candidate stocks
- Remind about position sizing and stops

**If Rally Attempt (Day 1-3):**
- Advise patience, do not buy ahead of FTD
- Suggest building watchlists

**If No Correction:**
- FTD analysis is not applicable in uptrend
- Redirect to Market Top Detector for defensive signals

---

## 6. Resources

**References:**

- `skills/ftd-detector/references/ftd_methodology.md`
- `skills/ftd-detector/references/post_ftd_guide.md`

**Scripts:**

- `skills/ftd-detector/scripts/_price_bars.py` (generated from `scripts/price_bars/`; do not edit)
- `skills/ftd-detector/scripts/fmp_client.py`
- `skills/ftd-detector/scripts/ftd_detector.py`
- `skills/ftd-detector/scripts/post_ftd_monitor.py`
- `skills/ftd-detector/scripts/rally_tracker.py`
- `skills/ftd-detector/scripts/report_generator.py`
