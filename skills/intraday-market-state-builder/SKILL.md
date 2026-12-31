---
name: intraday-market-state-builder
description: Build ordered, point-in-time intraday watchlist snapshots from timestamped bars and optional trades and quotes. Use for multi-symbol monitoring, late-data replay, VCP context or rebound research before ranking candidates. Offline, caller-supplied inputs only.
---

# Intraday Market State Builder

## Overview

Answer "What was visible at this cutoff?" for every symbol in registration order.
A delayed trade may enter a later snapshot. It cannot change the earlier one.
Keep the fixed-order view and let a downstream consumer rank a copy.

## When to Use

- Prepare 1- and 5-minute context for a watchlist, including symbols with no recent data.
- Compare a move through a frozen pivot with a rebound off an intraday low.
- Replay a feed correction or measure how long a local refresh takes.

## Prerequisites

Use Python 3.9+ with the standard library. Supply the session schedule, cutoff,
watchlist, price basis, source and receipt timestamps as specified in the
[input contract](references/contract.md). Ask for missing clock or feed metadata.
Never substitute event time for an unknown receipt time in a historical claim.
There is no feed subscription, AI call, scheduler, alert or order submission.

## Workflow

1. Freeze the ordered watchlist, any prior plan levels and the calendar.
   Keep the same run ID across cutoffs. Mark simulated or reconstructed inputs.
2. From the skill directory, replay the [fictional example](assets/replay.json)
   at its default cutoff and again after the correction. Compare the first result
   with the [expected snapshot](assets/snapshot.json).

```bash
python3 scripts/build_intraday_snapshot.py --input assets/replay.json
python3 scripts/build_intraday_snapshot.py --input assets/replay.json --as-of 2025-01-10T14:35:35Z
python3 scripts/benchmark.py
```

3. Inspect coverage before individual features. Keep missing, stale and invalid
   symbols visible. Never use a partial bar as completed confirmation. Read
   [flow conventions](references/flow.md) before interpreting trade direction.
4. For repeated calls use the incremental API in the input contract. Compare
   the same cutoff with the batch output before passing snapshots to a ranker.

## Output Format

The [snapshot schema](references/snapshot.schema.json) defines JSON for stdout
or a new file selected with `--output`. Each row carries independent bar and quote
quality. Null means unavailable. Exit 0 includes snapshots with unusable rows.
Exit 2 reports an input or file error on stderr. Benchmark timings cover local
processing on synthetic data only. Report the cutoff, coverage, unavailable
features and limitations in the user's language. Never infer an entry signal.
