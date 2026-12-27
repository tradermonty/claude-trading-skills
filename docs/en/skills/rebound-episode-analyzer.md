---
layout: default
title: "Rebound Episode Analyzer"
grand_parent: English
parent: Skill Guides
nav_order: 112
lang_peer: /ja/skills/rebound-episode-analyzer/
permalink: /en/skills/rebound-episode-analyzer/
generated: false
---

# Rebound Episode Analyzer
{: .no_toc }

How many distinct declines support a rebound strategy? Group repeat signals, then compare the initial purchase with a plan that allows add-ons under the same capital limit.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/rebound-episode-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/rebound-episode-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

In the first decline of the fictional example, a rule fires on three days. The strategy buys twice and skips one opportunity. If the price rebounds, both purchases can benefit from the same move. Counting the decline once lets you see how often that situation actually arose.

## 2. Prerequisites

Run from the repository root with Python 3.9 or later and a fresh output directory. The example uses only the standard library. For your own study, supply one close per session and declare the price basis, signal rule, execution lag, holding period, recovery and reset conditions. Use breadth and uptrend readings available by the signal close. Missing or stale readings leave the market regime unknown.

## 3. Quick start

<!-- exec: offline -->
```bash
python3 skills/rebound-episode-analyzer/scripts/rebound.py \
  --input skills/rebound-episode-analyzer/assets/example.json \
  --output-dir reports/rebound-demo
```

Try asking, “Which declines account for most of the five-session result, and how much did the second purchase change it?”

## 4. How it works

1. Scan closes in order. Use a drawdown from the running peak or a supplied signal flag. The first signal starts an episode without waiting for a later low.
2. Simulate a fill at the close after the declared lag. Divide the capital limit evenly among the permitted entries. Unused cash earns zero. All entries exit together after the specified number of sessions from the first fill.
3. Track recovery to the prior peak separately. A new episode requires the position to be flat and the reset rule to be satisfied. In the example, two consecutive closes at or above the reference level must be free of signals.
4. Match each first signal to an earlier non-signal date using drawdown and volatility through the preceding close. The control must have completed its holding period before the episode began. Keep unmatched cases in the report.

## 5. Check the example

The example has **9 signal days, 7 purchases and 4 episodes**. Three purchases were add-ons. Two signals were skipped. Three episodes have both an observed exit and a recovery.

In `signal_map.csv`, find the episode containing March 13, 2025. Locate the same ID in `episodes.csv`. The example uses adjusted closes, a 10% drawdown threshold, one session of lag and a five-session holding period.

| Observation | Expected result |
|---|---|
| Signals on March 13, 14 and 17 | One episode. The limit permits two purchases, so the third signal is skipped. |
| Fills on March 14 and 17 | The first purchase fills at 86, the second at 89. Each uses half of the 10,000 budget. |
| Recovery and exit | The close reaches the prior peak of 100 on March 20. Both positions exit at 101 on March 21. |
| March 27 signal | The reset has occurred. This signal gets a new episode ID. |
| May 6 decline | The series ends on May 8. The holding period and recovery are still incomplete. |

The example charges 10 basis points on each side. For the first decline, both strategies start with 10,000. Idle cash earns zero.

| Allocation | Net return on the full budget |
|---|---:|
| 5,000 at the first fill, 5,000 in cash (`first_only_net`) | +8.60% |
| 5,000 at each fill (`with_addons_net`) | +15.23% |
| 10,000 at the first fill (`same_spend_upfront_net`) | +17.21% |

Adding the second purchase improves the return by 6.63 percentage points versus keeping that money in cash. The second fill at 89 costs more than the first at 86. Splitting the purchases therefore reduces the return by 1.98 percentage points (`timing_delta`) versus committing the same amount at the first fill. The latter comparison uses the final amount deployed, which is known only afterward.

## 6. Reading the result

The first decline has no eligible historical control. Its `control_delta` is unavailable. When a match exists, the comparison uses `first_fill_net`, the return on the first tranche itself. The `first_only_net` denominator includes the idle cash.

Start with `summary.md`. For each signal, the study measures returns 1, 3, 5, 10 and 20 sessions after the lagged entry close. These hypothetical windows include skipped signals when prices are available. Check the sample count for each horizon. Longer windows near the end of the series may be incomplete.

Net returns include entry and exit costs. Maximum favorable and adverse excursions (MFE and MAE) use the observed closes before costs. Intraday highs and lows can fall outside that range.

In `report.json`, inspect results by market regime and the estimated mean after dropping the most influential episode. A change of sign means the conclusion depends heavily on that episode.

## 7. Good practice

Freeze the rules and matching tolerances before viewing returns. The study resamples whole episodes with a fixed seed to calculate 95% intervals. Each episode has the same weight. Fewer than two usable episodes leave the interval undefined. Overlapping windows across episodes can still share price moves. The fictional example illustrates the calculations and cannot establish a reliable trading effect.

## 8. Auditor handoff

Use `auditor_episodes.csv` for the Trading Strategy Auditor's rebound check. The export includes a period only when the trade has exited and recovery was observed on or after the first fill. Keep the full `episodes.csv` to see unfinished trades, early recoveries and declines still below the prior peak.

The two reports use different clocks. In the first episode, `recovery_sessions` counts five trading sessions from the March 13 signal to March 20. The auditor reads `entry_date` and `exit_date` as the first fill and recovery, six calendar days from March 14 to March 20. The March 21 trade exit is separate.

Register the export as an `episodes_csv` artifact in the audit manifest with its SHA-256 digest. Set `episodes.artifact_id` to that artifact's ID. The auditor counts non-overlapping periods.

## 9. Troubleshooting

If the matched sample is small, inspect the history available before the first signal and the matching tolerances. Record any revised specification as a separate study. If the 20-session sample is smaller than the five-session sample, check the last available date before interpreting the difference.

## 10. Reference

[Input formats and CLI](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/rebound-episode-analyzer/SKILL.md) · [Fictional input](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/rebound-episode-analyzer/assets/example.json) · [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }}) · [Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }})
