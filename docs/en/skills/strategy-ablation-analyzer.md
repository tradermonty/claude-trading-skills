---
layout: default
title: "Strategy Ablation Analyzer"
grand_parent: English
parent: Skill Guides
nav_order: 111
lang_peer: /ja/skills/strategy-ablation-analyzer/
permalink: /en/skills/strategy-ablation-analyzer/
generated: false
---

# Strategy Ablation Analyzer
{: .no_toc }

Would a strategy have done just as well by holding more cash? Compare the same dates with and without each rule, then check the result at matched market exposure.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-ablation-analyzer.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-ablation-analyzer){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

In the fictional example, a filter cuts market exposure in half during a decline. It loses less than the fully invested benchmark. A fixed allocation of 50% to the benchmark and 50% to cash does just as well. The comparison shows how much of the apparent benefit a simpler allocation can explain.

## 2. Prerequisites

Run from the repository root with Python and a fresh output directory. The example uses only the standard library. For your own study, supply a common plan and backtest results for each variant, the comparator and cash. Use the same capital, universe, costs and execution timing throughout.

## 3. Quick start

<!-- exec: offline -->
```bash
python3 skills/strategy-ablation-analyzer/scripts/ablate.py \
  --manifest skills/strategy-ablation-analyzer/assets/plan.json \
  --results skills/strategy-ablation-analyzer/assets/results.json \
  --output-dir reports/ablation-demo
```

Omit `--results` to prepare `grid.json` before running backtests. Keep its trial IDs and plan hash with the results.

## 4. How it works

The grid starts with the base strategy, adds each rule alone and then cumulatively in the declared order, and removes one rule at a time from the full strategy. Identical combinations share one trial ID. The report flags combinations that violate dependencies and excludes them from scoring.

## 5. Check the example

Start with `summary.md`. The fictional example reports `COMPLETE` because all 11 distinct trials are present. Each trial lost money over the eight sessions.

In `contributions.csv`, compare `add:confirm` (the rule alone minus the base) with `remove:confirm` (the full strategy minus the version without the rule). Both show the value of including the rule.

| Rule | Expected observation |
|---|---|
| `filter` | Adding it alone improves net return by 1.789 percentage points. A fixed 50% comparator and 50% cash produces the same return with different turnover. |
| `confirm` | It helps only in combination with `filter`. |
| `duplicate` | It contributes zero. |
| `churn` | Extra trading costs reduce net return. |

To check the filter, find the trial ID in the `positive` column of `add:filter`. Its `vs_matched` row has a zero estimate. Try `--explore filter churn` with a fresh output directory. This extra interaction is `unavailable` because the example lacks a run with just those two rules. The planned grid remains complete.

## 6. Reading the result

A **positive estimate** means higher compounded net return for `total_return` or a smaller peak-to-trough loss for `max_drawdown`. The raw `delta_max_drawdown` is negative when the loss shrinks. Read `report.json` for mean exposure, cumulative turnover and Sharpe alongside the primary metric. The exposure match uses the realized sample average and is a retrospective diagnostic.

## 7. Good practice

Choose the metric, rule order and interactions before viewing results. The seeded 95% intervals resample the same blocks of consecutive sessions across variants, wrapping to the start as needed. Block boundaries can change drawdowns. The intervals have no adjustment for testing many rules.

## 8. Journal and auditor handoff

Keep `journal.json` for the full grid. Use `journal-events.jsonl` for retrospective import of scored trials into the matching research journal revision. When available, copy `sensitivity.json` beside the audit manifest and add the record from `artifact.json` to its artifacts. A7 compares the full strategy and each eligible removal against the same comparator. This research step neither allocates portfolio capital nor places orders.

## 9. Troubleshooting

If dates differ, check that every series starts after the anchor and includes exactly the planned sessions. Supply daily rows in the order `[date, net_return, exposure, turnover]`. Long-only exposure ranges from 0 to 1. Missing runs leave the grid incomplete. A missing full run or eligible removal prevents A7 export.

## 10. Reference

[Input formats and CLI](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-ablation-analyzer/SKILL.md) · [Sample data](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-ablation-analyzer/assets) · [Strategy Research Journal]({{ '/en/skills/strategy-research-journal/' | relative_url }}) · [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }})
