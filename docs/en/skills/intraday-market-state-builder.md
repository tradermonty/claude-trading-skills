---
layout: default
title: "Intraday Market State Builder"
grand_parent: English
parent: Skill Guides
nav_order: 114
lang_peer: /ja/skills/intraday-market-state-builder/
permalink: /en/skills/intraday-market-state-builder/
generated: false
---

# Intraday Market State Builder
{: .no_toc }

Replay a watchlist at two cutoffs to see exactly when a delayed trade and a revised bar become visible.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/intraday-market-state-builder.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/intraday-market-state-builder){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

At 14:35:15 UTC a trader sees a completed one-minute bar close at 101. A later download shows 100.50 for the same minute. Which price could the trader have used? This experimental skill keeps the time of the market event and the time you received it separate. It returns each symbol in watchlist order, including those with no recent observations.

## 2. Prerequisites

Use Python 3.9 or later from the repository root. The example runs offline with the standard library. To use your own data, supply an ordered watchlist, session calendar, price basis and timestamped observations. Keep the original receipt times for corrections. Trades and quotes are optional.

## 3. Quick start

Replay the fictional session at its default cutoff, then move the cutoff forward 20 seconds.

```bash
python3 skills/intraday-market-state-builder/scripts/build_intraday_snapshot.py \
  --input skills/intraday-market-state-builder/assets/replay.json
```

```bash
python3 skills/intraday-market-state-builder/scripts/build_intraday_snapshot.py \
  --input skills/intraday-market-state-builder/assets/replay.json \
  --as-of 2025-01-10T14:35:35Z
```

Both commands print JSON. Use `--output` with a new file path to retain a snapshot.

## 4. How it works

1. Keep observations available by the cutoff. Apply each correction only after it arrives.
2. Separate completed bars from the bar still forming. Divide the last completed minute's volume by the median volume in the same minute on the previous `rvol_sessions` full trading days.
3. Check bar and quote freshness independently. Where quotes support an estimate of trade direction, keep unclassified volume visible alongside signed volume.

## 5. Check the example

Find `BREAK` in `rows`. Its planned pivot is 100. The sixth minute is still forming at 101.50. The fifth minute supplies the last completed close.

| Observation for BREAK | 14:35:15 UTC | 14:35:35 UTC |
|---|---:|---:|
| Completed close | 101.00 | 100.50 |
| Distance from pivot | +1.00% | +0.50% |
| Completed minute's volume | 300 | 400 |
| Relative volume vs. the median of 150 shares | 2.00× | 2.67× |
| Estimated signed volume | +20 | +13 |
| Volume with unknown direction | 10 | 10 |
| Current quote status | `ok` | `stale` |

A seven-share trade at 14:35:11 arrives at 14:35:22. The corrected bar arrives separately at 14:35:30. Move the cutoff to 14:35:25 to see the trade while the completed close is still 101. The quote was fresh when the trade occurred but has since aged past the sample’s ten-second limit.

Compare `BOUNCE`. Its last five closes are 49, 47, 45, 47 and 49. That recovery from 45 leaves it 2% below its opening price of 50 and three percentage points behind the benchmark. A rising price can still lag the market.

## 6. Reading the result

Check `coverage` before reading individual rows. Two of the four requested symbols are current. Then inspect `status`. The sample keeps `STALE` and `EMPTY` in place, with statuses `stale` and `missing`. For current rows inspect `features.last`, `features.pivot_distance_pct` and `features.rvol`. A missing value appears as `null`. The estimated `flow.signed_volume` depends on trade and quote coverage. Review `flow.unknown_volume` before drawing conclusions.

## 7. Good practice

Keep the run ID and watchlist fixed across cutoffs. When historical receipt times are unknown, label the reconstruction as a simulation. To measure local processing time for 100, 200 and 500 synthetic symbols, run the benchmark. Feed latency, model inference and order routing are outside the measurement.

<!-- exec: offline ci -->
```bash
python3 skills/intraday-market-state-builder/scripts/benchmark.py
```

For each cycle, compare `coverage`, the time to incorporate arrivals and recompute the snapshot (`incremental_ms`), and the full replay time (`batch_ms`). Check `batch_matches` for agreement between the two outputs.

## 8. Using other skills

Select candidates with [VCP Screener]({{ '/en/skills/vcp-screener/' | relative_url }}). After the previous regular close and before the next open, freeze the raw pivot, stop and maximum entry price from [Breakout Trade Planner]({{ '/en/skills/breakout-trade-planner/' | relative_url }}). Keep the original row order for the watchlist and rank a copy elsewhere.

[VCP Intraday Entry]({{ '/en/skills/vcp-intraday-entry/' | relative_url }}) checks its own frozen plan and completed regular-session five-minute bars. The sample's one-minute volume ratio uses two prior sessions. It cannot establish the five-minute volume confirmation that requires 20 prior full sessions. This snapshot does not estimate entry probabilities or send orders.

## 9. Troubleshooting

Exit code 0 can include `invalid`, `stale` or `missing` rows. Check timestamps, calendar coverage and price basis before using those rows. For exit code 2, read the input or file error on standard error. Include a UTC offset or `Z` in the cutoff.

## 10. Reference

[Input contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/references/contract.md) · [Trade direction](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/references/flow.md) · [Snapshot schema](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/references/snapshot.schema.json) · [Example snapshot](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/assets/snapshot.json) · [Fictional input](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/intraday-market-state-builder/assets/replay.json)
