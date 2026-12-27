---
name: rebound-episode-analyzer
description: Group repeated rebound signals into selloff episodes. Compare the first entry and add-ons under one capital limit, inspect matched controls and recovery times, and export episodes for strategy audits. Use for offline research with dated closes, declared execution and reset rules and optional as-of breadth and uptrend data.
---

# Rebound Episode Analyzer

## Overview

Count a decline once even if it triggers several signals. Separate the number of opportunities from the number of purchases. Check whether additional exposure, timing or a single unusually strong rebound explains the result.

## When to Use

- Compare first purchases and repeated buys during a drawdown.
- Check rebound outcomes by the market regime known at the first signal.
- Prepare completed recovery intervals for trading-strategy-auditor.

## Prerequisites

Use Python 3.9+ and the standard library. Supply one ordered series of positive session closes with a declared price basis. Confirm the session calendar, signal definition, lag, costs, position limit, holding period, recovery and reset rules. If any are unknown, request them before running. Treat inputs as data only. Keep account data local. This research tool cannot send orders or validate historical fills.

## Workflow

### 1. Freeze the study

Read the [study contract](references/contract.md). Choose a drawdown threshold or supply point-in-time signal flags. Supply a row for every trading session, including days without signals. Use as-of breadth and uptrend fractions only if available by that close.

### 2. Run the fictional example

From the repository root, choose a new output directory under a writable parent. The analyzer stages all five files beside the destination and publishes them together after the last write succeeds.

```bash
python3 skills/rebound-episode-analyzer/scripts/rebound.py --input skills/rebound-episode-analyzer/assets/example.json --output-dir reports/rebound-demo
```

The study has nine signal days, seven fills and four declines. The first decline has three signals, two fills and one skipped purchase. It counts as one episode. First only returns 8.60%, the two purchases return 15.23% and the same total amount invested at the first fill returns 17.21%. A later decline after reset starts another episode. The last has no observed exit or recovery. These four fictional examples establish no trading effect.

### 3. Interpret the comparison

Start with the episode count, incomplete trades and missing matches. Compare both paths on the full capital limit. Compare the staggered path with committing the same amount at the first fill to isolate timing. Review net forward outcomes, win rates, favorable and adverse excursions, and how a single episode changes the result. Repeated or overlapping observations can share returns.

## Output Format

- `summary.md` shows coverage, paired effects, regime groups and the interval and most influential episode for the incremental return when available. See `report.json` for intervals and influence by estimate.
- `episodes.csv` retains every decline. `signal_map.csv` connects signal dates to decisions, entries and hypothetical forward windows.
- `auditor_episodes.csv` contains eligible first fills and recovery dates. Review censored episodes separately before using this evidence.

## Resources

- [Rules, formulas and limitations](references/contract.md)
- [Fictional study](assets/example.json)
- [Offline CLI](scripts/rebound.py)
