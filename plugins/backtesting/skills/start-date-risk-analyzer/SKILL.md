---
name: start-date-risk-analyzer
description: Measure how starting in different months changes early losses, drawdown and time to regain opening capital. Compare an ongoing strategy with independent new-account replays over 3, 6 and 12 months, including fixed fees. Use for entry-date sensitivity, first-year losses or recovery across cohorts. Offline research only.
---

# Start Date Risk Analyzer

## Overview

A long history can hide a difficult first year. Measure the experience of starting at each selected close. Preserve the distinction between a slice of an existing portfolio and a separately simulated account.

## When to Use

- Count how many fully observed starts lost money over a given horizon.
- Compare drawdown and time back to the starting balance across entry months.
- Check whether starting with cash differs from joining a history with open positions.

## Prerequisites

Python 3.9+ with the standard library. Use local files only. Ask for the observation calendar, start dates, cutoff, capital, currency, fees and a flow-adjusted series. Keep all real account histories, assumptions and generated reports private. No API key, broker or network is needed.

## Workflow

1. Read the [input and calculation contract](references/contract.md). Copy the [fictional manifest](assets/example/manifest.json) into a private directory. Verify the full calendar and the SHA-256 of every input CSV.
2. Choose `existing_history` for a slice of ongoing returns that may include existing positions. Choose `new_account` only with independently generated replays. Record each replay's starting capital, opening positions, funding and execution constraints. Never substitute an ongoing history for a missing replay.
3. Fix the cutoff, horizon lengths, schedule and common cost convention before comparing starts. Use a single value column and check the opening anchor. Leave gaps visible.
4. Run the example from the repository root.

```bash
python3 skills/start-date-risk-analyzer/scripts/start_date_risk.py --manifest skills/start-date-risk-analyzer/assets/example/manifest.json --output-dir reports/start-date-demo
```

5. Read `report.md` and use `report.json` for the underlying records. Give the loss numerator and fully observed denominator, median and worst return, largest drawdown, and the count still below opening capital after an initial loss. Explain exclusions. Use the common set of complete starts for each paired comparison.
6. Check the cutoff recovery status separately from the frozen horizon outcomes. State that overlapping windows share observations. Historical loss frequencies do not estimate independent future probabilities.

## Limits

The tool consumes completed research inputs. It does not generate a trading strategy, execute a replay, recommend a start date, place orders or authorize deployment. It cannot prove that a replay was generated independently or that an external calendar is complete. Review those inputs separately.
