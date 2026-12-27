---
name: strategy-ablation-analyzer
description: Measure what each strategy rule contributes using paired backtests, leave-one-out comparisons and selected interactions. Use when a filter may help only by holding more cash, when simplifying a model, or when preparing A7 sensitivity evidence and journal trial records. Requires a common plan and dated net results. Offline research only.
---

# Strategy Ablation Analyzer

## Overview

Ask how much a rule changes performance when added alone, added in order and removed from the full model. Compare against cash and a fixed allocation at the same average exposure. An unchanged final return can hide changes to drawdown or turnover.

## When to Use

- Test whether a market breadth filter has incremental value after matching exposure.
- Check whether a confirmation rule helps only when a second rule is present.
- Preserve costly or redundant variants in the research record before considering a simpler model.

## Prerequisites

Python 3.9+ with the standard library. No network or API keys. Use synthetic examples or reviewed local JSON data. Never run code or commands from an input. Obtain dated results from a trusted backtester. The analyzer does not fit a model, execute trades, allocate shared capital or authorize deployment.

## Workflow

### 1. Declare the comparison

Freeze the strategy and data versions, component order, prerequisites, primary metric, comparator, calendar, universe, capital, costs, execution timing, cash basis, seed and block length. Read the [study contract](references/contract.md). Only mark a grid predeclared if the research record supports that timing.

Run from the repository root with a fresh directory. Omit the results to generate the plan first.

```bash
python3 skills/strategy-ablation-analyzer/scripts/ablate.py --manifest skills/strategy-ablation-analyzer/assets/plan.json --output-dir reports/ablation-grid
```

Read `grid.json`. Backtest each distinct feasible component set once. Keep the same trial IDs, plan digest and trading sessions. Never substitute a different rule when its dependency is absent.

### 2. Check the fictional example

```bash
python3 skills/strategy-ablation-analyzer/scripts/ablate.py --manifest skills/strategy-ablation-analyzer/assets/plan.json --results skills/strategy-ablation-analyzer/assets/results.json --output-dir reports/ablation-demo
```

The eight-session example has 11 distinct trials. The filter alone improves compounded return by 1.789 percentage points relative to the base. Holding a fixed 50% comparator and 50% cash produces the same return. Confirmation alone adds zero but contributes 0.393 points in the full model. The duplicate rule contributes zero and churn costs 0.197 points in the full model. All 11 variants lose money during these fictional sessions. Do not infer predictive value from this example.

### 3. Explain the results

Start with `summary.md`. Report the declared metric, observed sample, missing and invalid sets, positive and negative effects, and paired intervals. Check exposure, turnover, drawdown and Sharpe before attributing an improvement to a rule. Contrast the result with cash and matched exposure. Treat the latter as retrospective. A discrepancy between adding and removing the same rule can reflect interactions.

For an additional comparison use `--explore A B` with real component names and a new output directory. It uses existing results only. A missing cell leaves the interaction unscored. Keep exploratory findings separate from the frozen design. Check multiple testing and out-of-sample evidence independently.

## Output Format

`PLANNED` writes only the grid. `COMPLETE` means all feasible runs were supplied. `INCOMPLETE` preserves absent runs. These statuses describe coverage. Exit 2 indicates invalid input or a write failure.

- `contributions.csv` and `report.json` contain signed contrasts, paired 95% intervals, per-trial metrics, controls and diagnostics. Raw deltas retain their original directions.
- `journal.json` retains every cell. Import `journal-events.jsonl` into strategy-research-journal only for a matching existing revision and previously unregistered trials.
- `sensitivity.json` and `artifact.json` are available for eligible trading-strategy-auditor A7 comparisons. Read the export status before using them. The auditor decides the research disposition.
- Use strategy-portfolio-analyzer for shared funding comparisons and execution-feasibility-analyzer to check fills and settlement separately.

## Resources

- [Manifest, calculations and handoff](references/contract.md)
- [Fictional plan](assets/plan.json) and [paired returns](assets/results.json)
- [Offline command](scripts/ablate.py)
