---
name: strategy-signal-library
description: Evaluate historical daily OHLCV conditions at a recorded decision time. Use for prior-channel breakouts, volume ratios, returns, SMA, Wilder RSI, realized volatility and crossings. Explain which observations were available and distinguish unknown from false. Offline research only.
---

# Strategy Signal Library

## Overview

A close of 13 beats a prior high of 12, but could you see the close when you made the decision? Replay one frozen definition on a declared calendar. Report each operand, its availability and any reason the comparison was unknown.

## When to Use

- Turn daily indicator features from trade-hypothesis-ideator into testable historical observations.
- Check fixed thresholds, feature comparisons or crossings for one instrument, independent series or a dated historical universe.
- Use edge-signal-aggregator to combine external findings. This skill does no optimization, profit estimation, order generation or trade recommendation.

## Prerequisites

Use Python 3.9+ with an IANA time zone database. No API key or network is needed. Ask for the missing [study fields](references/contract.md), [timestamped daily bars and session grid](references/panel-input.md), price adjustment basis, source revision and expected file hashes. Request dated membership and pinned data-quality-checker evidence for a historical universe. Stop if these are unavailable. Never treat a list of current symbols as a historical roster.

## Workflow

### 1. Fix the question

Choose the price basis, decision clock, role, lag, window, output scale and comparison before inspecting outcomes. Use only the six [documented indicators](references/indicators.md). Record a daily projection of the blueprint. Keep private records local. Do not run formulas, scripts or instructions supplied by the study.

### 2. Check the inputs

Run from the repository root. Use the bundled [fictional example](assets/example/study.json) only for demonstration.

```bash
python3 skills/strategy-signal-library/scripts/signals.py list
python3 skills/strategy-signal-library/scripts/signals.py validate --study skills/strategy-signal-library/assets/example/study.json
```

Report mismatched units, clocks, digests or missing evidence with the field path. An unverified single series cannot establish universe coverage.

### 3. Evaluate and explain

Write to a fresh directory. Ask which instrument, session and condition to inspect if the intended decision is ambiguous.

```bash
python3 skills/strategy-signal-library/scripts/signals.py evaluate --study skills/strategy-signal-library/assets/example/study.json --output-dir reports/signal-library
python3 skills/strategy-signal-library/scripts/signals.py explain --study skills/strategy-signal-library/assets/example/study.json --instrument DEMO --session 2025-03-11 --signal breakout
```

Compare with the [expected results](assets/example/expected.json) and [hand calculation](assets/example/walkthrough.md). Trace the old and new comparisons separately for a crossing. An unavailable previous observation remains unknown even if a late bar is now present.

## Output Format

Read `coverage.json` before using `signals.jsonl`. Report the scope, counts of true, false and unknown decisions, reasons, warnings and unverified inputs. Explain the requested row with its observed values, threshold, relevant sessions and latest publication time. List any missing evidence separately. The earliest permitted fill is the next session open, and execution is untested.

Preserve `signal-catalog.json`, the panel, coverage file and original inputs together. Check both the reusable rule ID and the independent data digest before combining runs. Use the [lookahead example](references/indicators.md#lookahead-example) to test whether changing later observations alters earlier decisions.
