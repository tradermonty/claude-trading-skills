---
layout: default
title: "Strategy Robustness Tester"
grand_parent: English
parent: Skill Guides
nav_order: 118
lang_peer: /ja/skills/strategy-robustness-tester/
permalink: /en/skills/strategy-robustness-tester/
generated: false
---

# Strategy Robustness Tester
{: .no_toc }

A one-session delay can erase a backtest advantage. Replay the rule under a frozen plan and see which change mattered.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/strategy-robustness-tester.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/strategy-robustness-tester){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. What the example shows

The fictional rule buys when the close first rises above its 20-session moving average, then exits at or below the average. Both orders normally fill at the next open. Over 180 return sessions the external benchmark gained 2.00%. The following differences use unrounded results after fees and slippage.

| Single change | Net return | Difference from benchmark |
|---|---:|---:|
| Original 20-session rule | 4.58% | +2.58 pp |
| 19 sessions | 4.58% | +2.58 pp |
| 21 sessions | 4.78% | +2.79 pp |
| Enter one extra session later | 1.38% | −0.61 pp |
| Exit one extra session later | 2.16% | +0.17 pp |

The neighbors retained the advantage. Late entry erased it. The rerun also changed the number of round trips from eight to seven. A shifted return series would miss that change.

## 2. Run the offline example

Use Python 3.9+ from the repository root and three fresh directories. The first command prints the count before any reruns start. Review the planned cells first. The second command uses the fictional runner. The third checks the received paths and records the results.

<!-- exec: offline -->
```bash
python3 skills/strategy-robustness-tester/scripts/robustness.py prepare --study skills/strategy-robustness-tester/assets/example/study.json --output-dir reports/robust-plan
python3 skills/strategy-robustness-tester/scripts/robustness.py demo --plan reports/robust-plan/plan.json --output-dir reports/robust-runs
python3 skills/strategy-robustness-tester/scripts/robustness.py evaluate --plan reports/robust-plan/plan.json --results reports/robust-runs/results.json --output-dir reports/robust-evaluation
```

## 3. Read the report

In `reports/robust-evaluation/robustness.json`, first check `status`, `counts`, `baseline_match` and `zero_noise_match`. The example completes 14 requests. It includes three noisy paths, a zero-noise replay and five randomized entry paths alongside the five comparisons above. In `variants.csv` check the entries with a sign reversal and compare cost, turnover, exposure and missed fills.

All five randomized paths have different exposure and trade counts from the original. The overall percentile is descriptive. The matched percentile stays empty. Five simulations are too few to draw general conclusions. This fictional study illustrates the mechanics.

## 4. Use your own rule

Start with the [input contract](https://github.com/tradermonty/claude-trading-skills/blob/main/skills/strategy-robustness-tester/references/contract.md). Supply dated net returns for the original strategy and the same external benchmark, a complete session calendar with OHLC prices, trading costs and a versioned local runner. Set bounds, seeds, sample requirements and a hard rerun budget before testing.

Use `prepare` and pass its requests and frozen study to your trusted local backtester. Replace the demo step with the resulting JSON array. An incomplete grid or failed baseline check withholds the sensitivity export. Reconcile every trial in `journal.json`, including failures. A grid chosen after reviewing results must remain retrospective.

## 5. Next step

Only parameter and delay results enter the A7 export. When available, attach the artifact and its unchanged sensitivity file to the matching [Trading Strategy Auditor]({{ '/en/skills/trading-strategy-auditor/' | relative_url }}) study. Check its run ID, comparator, metric, minimum improvement, period and evidence of prior registration. Keep later evaluation data separate. For a change that removes a rule, use [Strategy Ablation Analyzer]({{ '/en/skills/strategy-ablation-analyzer/' | relative_url }}).
