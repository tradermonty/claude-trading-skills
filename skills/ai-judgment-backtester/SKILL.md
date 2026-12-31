---
name: ai-judgment-backtester
description: Compare recorded AI judgments with the original rules and a feature-only ranking after costs. Use for paired intraday replay, five-slot selection, delayed entries, order flow comparisons or estimating the incremental contribution of Jev.
---

# AI Judgment Backtester

## Overview

When thirty candidates compete for five places, does adding a recorded judgment
improve the outcome after spreads, delays and missed trades? Compare independent
cash portfolios on a common clock. Keep each rejected or unavailable observation.

## When to Use

- Separate reordering a shortlist from waiting for a later setup.
- Assess recorded judgments against rules, a fixed feature score and optional
  five-minute VCP evidence.
- Investigate a change in sampling frequency or a paired order flow input.

## Prerequisites

Use Python 3.9+ with the standard library. Ask for the frozen plan, timestamped
candidate universe, judgments and executable quote history. If these are missing,
offer the fictional example and explain which comparison lacks evidence.
Keep all real inputs and results private. No provider or broker is contacted.

## Workflow

1. From the extracted skill directory, replay the
   [fictional scenarios](assets/scenarios.json).

```bash
python3 scripts/backtest_judgments.py --demo
```

2. Read the [experiment contract](references/contract.md). Freeze eligibility,
   clock, exit policy, costs and model versions before reviewing outcomes.
   For local Trade Radar snapshots, rankings and monitor changes, use the
   [import guide](references/import.md). Keep retrospective work separate.
3. Run the paired comparison in a fresh private output directory. Inspect
   candidate-level exclusions and funding conflicts before reading returns.
4. Compare AI against features first. Inspect the same-day differences,
   opportunity count, exposure, drawdown and independent episode count.
   Review missing evidence, ties and adverse results. Use the
   [handoff guide](references/handoff.md) for additional checks.

## Output Format

Give the mode, comparison policy, observed net difference and complete-pair
coverage. Distinguish all eligible opportunities from selected-only outcomes.
Report uncertainty and limitations in the user's language. A score is not
a win probability. No replay can authorize trading, alerts or execution.
