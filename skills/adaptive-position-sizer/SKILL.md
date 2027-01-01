---
name: adaptive-position-sizer
description: Test whether sizing trades by predicted net R improves a frozen strategy after costs. Use for offline walk-forward comparisons of fixed risk, a simple rule and Ridge sizing with portfolio caps, matched risk and a final holdout.
---

# Adaptive Position Sizer

## Overview

Would taking more risk on some trades improve net Sharpe without increasing maximum drawdown? Keep the strategy and trade order fixed. Measure how much risk each account actually deployed and which opportunities it could fund.

## When to Use

- Compare adaptive risk per trade with fixed sizing on a historical long-equity strategy.
- Check whether a simple rule explains the same improvement or an unusually profitable trade dominates the result.
- For a single share-count calculation use Position Sizer. For chart prioritization use AI Trade Opportunity Ranker.

## Prerequisites

Use Python 3.9+ and local study files. No API key or brokerage access is needed. Ask for the frozen strategy version, all opportunities and feature times, outcomes, session marks, risk limits, costs and dated fixed-risk reference. Keep private inputs outside the repository. A summary return cannot establish baseline parity.

## Workflow

### 1. Freeze the study

Review the [study contract](references/contract.md). Reserve an untouched final period. Run this [fictional example](assets/example/study.json) from the repository root with new output directories.

```bash
python3 skills/adaptive-position-sizer/scripts/adaptive.py prepare --study skills/adaptive-position-sizer/assets/example --output-dir reports/sizing-plan
```

Archive the plan digest separately. Never change a feature, penalty, cutoff or evaluation period in response to the holdout. Record prior trials and any previous use.

### 2. Evaluate the frozen plan

```bash
python3 skills/adaptive-position-sizer/scripts/adaptive.py evaluate --study skills/adaptive-position-sizer/assets/example --plan reports/sizing-plan/plan.json --output-dir reports/sizing-run
```

Check baseline parity and data coverage first. Compare actual risk, drawdown and paired uncertainty before interpreting net Sharpe. Inspect fallback rows, simultaneous opportunities, higher costs and dependence on the largest winner.

Require comparable mean deployed risk against all three controls, including the simple rule. Check `constant_multiplier.feasible` before attributing an improvement to Ridge. If one fixed multiplier reproduces every holdout fill, retain fixed sizing whenever the evidence is otherwise conclusive.

## Output Format

Read `report.md` and `results.json` for the decision and reasons. Use `decisions.csv` and dated account series to audit sizes and carry. A forward-test candidate needs independent evaluation. Inconclusive evidence cannot justify a change. This offline experiment issues no orders or live recommendations.

## Resources

- [Input, method and output contract](references/contract.md)
- [Command-line tool](scripts/adaptive.py)
- [Fictional study](assets/example/study.json)
