---
layout: default
title: "AI Judgment Backtester"
grand_parent: English
parent: Skill Guides
nav_order: 122
lang_peer: /ja/skills/ai-judgment-backtester/
permalink: /en/skills/ai-judgment-backtester/
generated: false
---

# AI Judgment Backtester
{: .no_toc }

If thirty symbols qualify for five places, does adding an AI judgment improve the result after costs? Test the names chosen and the cost of waiting on the same historical clock.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/ai-judgment-backtester.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/ai-judgment-backtester){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Run the offline example

From the repository root, use Python 3.9 or newer. All quotes, symbols and judgments in this example are fictional. It needs no API key or network connection.

<!-- exec: offline ci -->
```bash
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py --demo
```

Each policy starts with $50,000, five slots and $10,000 per attempt. After a two-second review and another 250 ms of delay, use the next ask. Exit on the first bid at least 60 seconds later. Slippage is two basis points and fees are one basis point per side.

## 2. Inspect the decisions

| Fictional case | What changed | After costs |
|---|---|---|
| January 6 selection | AI left out SIM001 from the original list and SIM005 from the feature shortlist | Avoided a $995.64 loss and missed a $587.88 gain. AI trailed the feature portfolio by $494.85 that day. |
| January 7, SIM002 | Waited five minutes on the same symbol | A $401.82 loss became a $513.85 gain. |
| January 7, SIM007 | Waited the same five minutes | The delayed entry exceeded the $102 cap. The earlier trade gained $389.94. |

January 8 had no eligible names, January 9 had a timeout and January 10 had an explicit abstention. The first and last of these sessions were flat for AI. The timeout left that pair incomplete.

Across four of five sessions and 35 eligible symbol observations, AI gained $1,026.53 over the original rules and $36.82 over features alone. For the latter comparison the daily mean was $9.21 with a resampled 95% range of −$369.65 to +$394.30. Four fictional days cannot demonstrate a Jev advantage.

## 3. Replay private records

Keep real files outside the repository. From the repository root, use a new destination for each run. In the extracted package directory, omit the `skills/ai-judgment-backtester/` prefix.

```bash
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py --demo --output-dir sample
python3 skills/ai-judgment-backtester/scripts/backtest_judgments.py --input sample/experiment.json --output-dir replay
```

- `experiment.json` holds the frozen plan, full candidate universe, decision times and subsequent quote tape. Label fictional studies `simulation`, later reconstructions `retrospective` and contemporaneous evidence `recorded`.
- Start with `comparisons.ai_vs_features` in `results.json`. Inspect `selection_only_vs_features` for ranking and `timing_only_vs_fixed_features` for waiting or skipping on the same original shortlist in the same priority order. The effects need not add up.
- `report.md` summarizes additions, displacements, daily net differences, drawdown, exposure, fills, abstentions, excursions and latency. Keep filled-only trade performance separate from portfolio outcomes.

For a [market snapshot]({{ '/en/skills/intraday-market-state-builder/' | relative_url }}) and the [decision matrix]({{ '/en/skills/ai-trade-opportunity-ranker/' | relative_url }}), follow the bundled `references/import.md` and adapt `assets/radar-manifest.json` for `--radar`. Monitor events audit state changes. Supply separate executable quotes.

## 4. Keep comparisons separate

- Benchmark VCP against completed five-minute signals. Measure the effect of one-minute sampling within each policy. Minute bars cannot establish second-level fills.
- For estimated order flow, record matched decisions for the same observations with and without the extra input.
- Give each selloff a stable `episode_id`. Check independent group counts and reserve later untouched periods for evaluating frozen scores. The replay cannot route orders.
