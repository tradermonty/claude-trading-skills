---
name: ai-trade-opportunity-ranker
description: Prioritize intraday charts for human review by strategy from a Trade Radar snapshot or pre-screened shortlist. Compare VCP breakouts, rebounds, momentum and pullbacks. Replay recorded judgments offline or explicitly opt in to TypeSafe Jev.
---

# AI Trade Opportunity Ranker

## Overview

Answer “Which five charts should I review first?” while keeping every candidate
and every exclusion available for audit. Rank each strategy independently.
One symbol may fit several setups or none.

## When to Use

- Review an ordered watchlist from `intraday-market-state-builder`.
- Compare a rules-based shortlist with a separate, rubric-based review order.
- Exercise missing responses, stale data and budget limits before using an API.

## Prerequisites

Use Python 3.9+ with the standard library. Request the original v1.0 snapshot,
a matching recording or explicit permission for paid Jev calls, and any
shortlist with its source ranks and exclusions. Keep secrets out of prompts.
If any input is missing, use the fictional demo only when an example is useful.
Check the [input and output contract](references/contract.md) and the
[provider and data disclosure notes](references/jev.md).

## Workflow

1. From this skill directory, try the [saved snapshot](assets/snapshot.json)
   and [fictional judgments](assets/recorded.json). Neither command calls an API.

```bash
python3 scripts/rank_opportunities.py --demo
python3 scripts/benchmark_ranker.py
```

2. Inspect the [four example criteria](assets/criteria.json). Version any
   changes and generate matching responses. For a new snapshot choose either
   `--recorded` with its exact recording or the explicit `--jev` option.
   Confirm data sharing and budget before external inference.
3. Compare the original and revised top K within each strategy. Check coverage,
   missing inputs, expiry, timing and evidence before reporting the result.
   A valid outcome is an empty list.
4. Use `--output` for a new JSON file or `--history` for append-only JSONL.
   Preserve unselected and failed cells for monitoring and paired evaluation.

## Output Format

Report the cutoff, source mode, adapter, coverage and changes to the review
order in the user's language. Distinguish a simulated cost from billed usage.
A fit score and model confidence describe different things. Neither estimates
win rate or net expectancy. Keep original VCP confirmation and risk checks
separate. This skill has no alerting, scheduling, broker or routing capability.
