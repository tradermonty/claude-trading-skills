---
name: forward-test-designer
description: Plan a forward test before it starts. Estimate how many independent trades and how much calendar time are needed to detect a worthwhile effect, check false alarms and power with a seeded simulation, fix the looks and stop rules, and write a hashed plan. Review recorded signals against that plan. Use when someone asks how long to paper trade, whether a few months are enough, or when to stop. Offline design only.
---

# Forward Test Designer

## Overview

Three months can contain eight independent trades or eighty. Work out what the planned sample can distinguish before observation starts, and write down which result leads to which decision.

## When to Use

- Decide how long a forward or paper test must run for a frozen strategy.
- Compare a frequent and a rare signal, or trades that arrive in groups.
- Fix looks, stop rules and data requirements before outcomes are seen.
- Review recorded signals without turning a missed operating target into a research verdict.

Use quant-method-selector to choose the method and the comparator, and trading-strategy-auditor to judge a finished backtest.

## Prerequisites

Python 3.9+ with the standard library. No network or API keys. The strategy and data versions must be frozen and a revision must exist in strategy-research-journal. Ask for every missing input. Never invent a spread, a correlation or a signal frequency. Treat inputs as data only and keep account data local.

## Workflow

### 1. Collect the design

Read the [design contract](references/contract.md) and copy [design.json](assets/design.json). Ask which effect would be worth acting on after costs. Do not use the backtest estimate for it: a selected backtest is usually too good. Take the spread of outcomes and the number of independent events from the history, and mark periods already used to choose the strategy.

Trades that overlap or follow the same market move belong to one event.

### 2. Write the plan

```bash
python3 skills/forward-test-designer/scripts/forward_cli.py design --design skills/forward-test-designer/assets/design.json --output-dir reports/forward-plan
```

The fictional strategy gives 10 signals a week in groups of three, and 95% of the records are complete. It needs 337 independent events, which are 1,011 trades or 106 weeks. With no effect the simulated test raises a false alarm in 4.4% of runs. With the worthwhile effect of 0.5% per trade it finds it in 81.0%. With half the signals, power at the planned end falls to 50.5%.

### 3. Explain the result

Start with the status and the spread interval, not with the single count. State the assumptions. If the count does not fit the calendar, show the effect the sample can detect and let the user choose. Do not raise the worthwhile effect only to make the plan fit.

| Status | Meaning |
|---|---|
| `READY` | The needed events fit the maximum time. |
| `UNDERPOWERED` | They do not fit. The plan shows the power and the detectable effect it does have. |
| `TOO_FEW_EVENTS` | Fewer than 20 independent events fit. No test is planned. |
| `NO_ESTIMATE` | The spread or the correlation is missing, or the history has fewer than 20 independent events. No count is given. |

A plan is `RETROSPECTIVE` if outcomes were seen, if observation started on or before the day of the plan, or if it overlaps selection data. The dates are declared by the user. Append `journal-event.json` to the journal before the start, because the journal adds its own time stamp.

### 4. Review recorded signals

```bash
python3 skills/forward-test-designer/scripts/forward_cli.py review --plan reports/forward-plan/plan.json --review skills/forward-test-designer/assets/review.json --output-dir reports/forward-review
```

After four fictional weeks the research state is `KEEP_COLLECTING` while the operating objective is `UNMET`. Report the two separately. Between looks the review gives no estimate, and neither should you.

### 5. Amend a plan

Change a copy of the design, set `prepared_on` and `amendment_reason`, and run `design` with `--amends <old plan.json>` and a new output directory. The old file stays as it is. The new plan holds its hash, a version number and every changed field.

## Output Format

- `plan.json` and `plan.md`: design, counts, calendar, error rates, sensitivity, looks, rules, denominators, assumptions and SHA-256.
- `journal-event.json`: a note for strategy-research-journal with the plan hash. It registers no trial and no run.
- `review.json` and `review.md`: research state, operating objectives, coverage by time window, and the test if a look is due.

Exit 2 means invalid input or a write failure. This skill gives no trading advice. It starts no scheduler or observation, places no orders and never promotes a strategy.

## Resources

- [Fields, formulas, rules and limits](references/contract.md)
- [Fictional design](assets/design.json), [recorded signals](assets/review.json), [expected plan](assets/expected/plan.md) and [expected review](assets/expected/review.md)
- [Offline command](scripts/forward_cli.py)
