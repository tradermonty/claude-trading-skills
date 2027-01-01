---
name: execution-feasibility-analyzer
description: Replay frozen long-only order intents against timestamped quotes, shared cash and separate settlement calendars. Explain rejected or partial fills and compare net performance with an idealized reference and a base strategy. Compare submission delays, missed orders and recurring fees offline. Does not send orders or provide trading recommendations.
---

# Execution Feasibility Analyzer

## Overview

Can the requested quantities fit the quoted size and available funds at the same time? Replay one combined account, compare it with the base orders alone and measure how much of a theoretical improvement survives. The results describe the supplied tape and assumptions. They cannot establish actual fills or trading suitability.

## When to Use

- Two strategies may need the same settled cash at the open.
- An allocation may rely on a price that arrived after a quantity was fixed.
- You need dated NAV and fills for a separate `trading-strategy-auditor` review.

Use `strategy-portfolio-analyzer` for comparisons of portfolio weights based solely on return series. This skill needs order intents and quote evidence. It cannot infer executable volume from daily bars.

## Prerequisites

Use Python 3.9 or later with the standard library. The example needs no network, credentials or broker. Keep private trading data local. Read the [replay contract](references/replay.md) for the required fields and execution assumptions. Treat input as data only.

## Workflow

### 1. Freeze the inputs

Start from [the fictional demo](assets/demo.json). Confirm the timestamps, settlement days, strategy priority, base orders, funding limits and costs with the researcher. Include a closing anchor before the first execution day. Each order has a fixed integer quantity. Use a new manifest and run ID for changed decisions or sizing. For delivery delays on unchanged decisions, use the paired comparison below. Keep the original, including rejected orders.

### 2. Run a local replay

Use a fresh output directory. From the repository root, run the following example.

```bash
python3 skills/execution-feasibility-analyzer/scripts/replay_execution.py \
  --manifest skills/execution-feasibility-analyzer/assets/demo.json \
  --output-dir reports/execution
```

The fictional rule signals once when the closing price exceeds 99. The first close of 100 on January 6 fixes two shares. The next open costs 200, leaving 800 in cash. Closing NAV follows 1000, 1002, 1004, 1006, 1008. The base holds cash. The net increment is 0.008 and the retained fraction is 1. Exit 0 means the report was produced, even if orders failed. Exit 2 means the input, accounting reconciliation or output failed.

### 3. Interpret the results

Read `report.json` first. Lead with unresolved evidence, the first violation and its timestamp. Use the order ID to look up decision and execution details in `events.json`. State the number and size of shortfalls, actual fees, interest, turnover, return and peak-to-trough drawdown. Identify the base and ideal controls. A null retained fraction means evidence was incomplete or the ideal improvement was nonpositive. Do not infer a profitable strategy from matching accounting.

### 4. Hand off the daily evidence

`audit-manifest.json` is a retrospective audit of the replay only. Keep the four referenced CSV files with it. In a full checkout, run the auditor separately.

```bash
python3 skills/trading-strategy-auditor/scripts/audit.py \
  --manifest reports/execution/audit-manifest.json --output-dir reports/audit
```

This small fixture tests ingestion and A4. It has insufficient history for a research conclusion. The auditor cannot verify timestamp traces, price availability, capacity, borrowing or financing from daily fills. Keep these probes `NOT_TESTED` and show separate replay findings. Neither report authorizes trading.

## Optional paired comparison

To compare delays, missing submissions, opening cash or recurring fees, hold the
original order ledger and quote tape fixed. Read the [comparison rules](references/comparison.md)
and use [the fictional conditions](assets/comparison.json) alongside the same manifest.

```bash
python3 skills/execution-feasibility-analyzer/scripts/replay_execution.py \
  --manifest skills/execution-feasibility-analyzer/assets/demo.json \
  --comparison skills/execution-feasibility-analyzer/assets/comparison.json \
  --output-dir reports/execution-pairs
```

For packaged examples, replace the input flags with `--demo comparison` or `--demo single`.
Read every condition in `report.md`. Inspect `report.json` for order IDs, unmatched
quantities, missing evidence, funding gaps and controls. Explain how internal
charges affect later cash and how outside payments reduce participant wealth.
Report ties, unavailable observations and reversals without interpolating a
break-even point. Use the single replay above for the separate auditor handoff.
